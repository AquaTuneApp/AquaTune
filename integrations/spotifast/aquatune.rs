// SPDX-License-Identifier: GPL-3.0-only
//! Native AquaTune page. The companion owns the catalog and package store.
use serde_json::{Value, json};
use std::io::Write;
use std::process::{Command, Stdio};
use std::sync::{Arc, Mutex};

type Shared = Arc<Mutex<Catalog>>;

#[derive(Default)]
struct Catalog {
    query: String,
    kind: String,
    pending: Option<String>,
    page: Value,
    generation: usize,
    page_id: usize,
    back: Vec<(usize, Value)>,
}

impl Catalog {
    fn installing(&self) -> bool {
        self.pending.as_deref() == Some("install") || self.page["restart"] == true
    }

    fn remember(&mut self) {
        self.back.push((self.page_id, self.page.take()));
    }

    fn go_back(&mut self) -> bool {
        let Some((id, page)) = self.back.pop() else {
            return false;
        };
        if let Some(query) = page["query"].as_str() {
            self.query = query.to_owned();
        }
        self.page = page;
        self.page_id = id;
        self.pending = None;
        true
    }
}

fn id() -> egui::Id {
    egui::Id::unique("aquatune-market")
}

fn aquatune() -> Command {
    let name = if cfg!(windows) {
        "aquatune.exe"
    } else {
        "aquatune"
    };
    let exe = std::env::current_exe()
        .ok()
        .map(|path| path.with_file_name(name))
        .filter(|path| path.is_file())
        .unwrap_or_else(|| name.into());
    let command = Command::new(exe);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        let mut command = command;
        command.creation_flags(0x08000000); // CREATE_NO_WINDOW
        command
    }
    #[cfg(not(windows))]
    command
}

fn request(payload: &Value) -> Result<Value, String> {
    let mut child = aquatune()
        .arg("ui")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .map_err(|e| format!("Start AquaTune: {e}"))?;
    if let Some(mut input) = child.stdin.take() {
        input
            .write_all(payload.to_string().as_bytes())
            .map_err(|e| e.to_string())?;
    }
    let output = child.wait_with_output().map_err(|e| e.to_string())?;
    serde_json::from_slice(&output.stdout).map_err(|_| "Update your AquaTune CLI.".into())
}

fn load(ctx: egui::Context, shared: Shared, mut action: Value) {
    let Ok(mut state) = shared.lock() else { return };
    state.generation += 1;
    if action["op"] == "back" {
        if state.go_back() {
            return;
        }
        state.query.clear();
        action = json!({"op":"search","kind":state.kind});
    }
    if matches!(
        action["op"].as_str(),
        Some("download" | "listing" | "review")
    ) {
        state.remember();
    }
    state.pending = action["op"].as_str().map(str::to_owned);
    let current = state.generation;
    drop(state);
    std::thread::spawn(move || {
        let page = request(&action).unwrap_or_else(|error| json!({"title":error,"error":true}));
        if let Ok(mut state) = shared.lock()
            && state.generation == current
        {
            if page["kind"] == "installed" {
                state.kind = "installed".to_owned();
                state.back.clear();
            } else if action["op"] == "search" {
                if page["listing"] == true || page["prompt"] == true {
                    if state.page["kind"] == action["kind"] {
                        state.remember();
                    }
                } else {
                    state.back.clear();
                }
            }
            if action["op"] == "control" && page["error"] == true {
                state.page["title"] = page["title"].clone();
            } else {
                state.page = page;
                state.page_id = current;
            }
            state.pending = None;
        }
        ctx.request_repaint();
    });
}

pub(super) fn open(ctx: &egui::Context) {
    if let Some(shared) = ctx.data(|d| d.get_temp::<Shared>(id()))
        && shared.lock().is_ok_and(|state| state.installing())
    {
        return;
    }
    let shared = Shared::default();
    if let Ok(mut state) = shared.lock() {
        state.kind = "extension".to_owned();
    }
    ctx.data_mut(|d| d.insert_temp(id(), shared.clone()));
    load(
        ctx.clone(),
        shared,
        json!({"op":"search","kind":"extension"}),
    );
}

pub(super) fn active(ctx: &egui::Context) -> bool {
    ctx.data(|d| d.get_temp::<Shared>(id()).is_some())
}

fn close(ctx: &egui::Context) {
    ctx.data_mut(|d| d.remove::<Shared>(id()));
    ctx.request_repaint();
}

pub(super) fn start(ctx: &egui::Context) {
    let startup = id().with("runtime-started");
    let launch = ctx.data_mut(|data| {
        if data.get_temp::<bool>(startup).is_some() {
            false
        } else {
            data.insert_temp(startup, true);
            true
        }
    });
    if launch && !cfg!(feature = "demo") {
        std::thread::spawn(|| {
            let _ = aquatune().arg("engine").stdin(Stdio::null()).status();
        });
    }
    let poll = id().with("launch-request");
    let check = ctx.data_mut(|d| {
        if d.get_temp::<std::time::Instant>(poll)
            .is_some_and(|t| t.elapsed().as_millis() < 550)
        {
            return false;
        }
        d.insert_temp(poll, std::time::Instant::now());
        true
    });
    if check {
        let root = std::env::var_os("AQUATUNE_HOME")
            .map(std::path::PathBuf::from)
            .or_else(|| {
                #[cfg(windows)]
                let config = std::env::var_os("APPDATA").map(std::path::PathBuf::from)?;
                #[cfg(not(windows))]
                let config = std::env::var_os("XDG_CONFIG_HOME")
                    .map(std::path::PathBuf::from)
                    .or_else(|| {
                        std::env::var_os("HOME")
                            .map(|h| std::path::PathBuf::from(h).join(".config"))
                    })?;
                Some(config.join("aquatune"))
            });
        if let Some(root) = root {
            let signal = root.join("open-marketplace");
            let config = std::env::var("AQUATUNE_SPOTIFAST_CONFIG").unwrap_or_default();
            if signal.is_file()
                && std::fs::read_to_string(&signal).is_ok_and(|value| value == config)
                && std::fs::remove_file(signal).is_ok()
            {
                open(ctx);
            }
        }
    }
}

fn buttons(ui: &mut egui::Ui, row: &Value, action: &mut Option<Value>) {
    ui.horizontal_wrapped(|ui| {
        if let Some(buttons) = row["actions"].as_array() {
            for button in buttons {
                let label = button["label"].as_str().unwrap_or_default();
                let mut control = egui::Button::new(label);
                if matches!(
                    button["op"].as_str(),
                    Some("listing" | "install" | "download")
                ) {
                    control = egui::Button::new(
                        egui::RichText::new(label)
                            .color(egui::Color32::from_rgb(7, 26, 41))
                            .strong(),
                    )
                    .fill(egui::Color32::from_rgb(94, 222, 251));
                }
                if ui.add(control).clicked() {
                    *action = Some(button.clone());
                }
            }
        }
    });
}

fn rows(ui: &mut egui::Ui, data: &Value, grid: bool, action: &mut Option<Value>) {
    let Some(rows) = data["rows"].as_array() else {
        return;
    };
    let cols = if grid {
        ((ui.available_width() + 12.0) / 246.0)
            .floor()
            .clamp(1.0, 5.0) as usize
    } else {
        1
    };
    for (chunk, group) in rows.chunks(cols).enumerate() {
        ui.push_id(chunk, |ui| {
            ui.columns(cols, |columns| {
                for (ui, row) in columns.iter_mut().zip(group) {
                    egui::Frame::new()
                        .fill(ui.visuals().faint_bg_color)
                        .corner_radius(12)
                        .inner_margin(14)
                        .show(ui, |ui| {
                            ui.set_width(ui.available_width().max(30.0));
                            let name = row["name"].as_str().unwrap_or_default();
                            let detail = row["detail"].as_str().unwrap_or_default();
                            if grid && name.contains('/') {
                                let (owner, slug) = name.split_once('/').unwrap_or_default();
                                let label = slug
                                    .split(['-', '_'])
                                    .filter_map(|word| {
                                        let mut chars = word.chars();
                                        let initial = chars.next()?;
                                        Some(format!(
                                            "{}{}",
                                            initial.to_uppercase(),
                                            chars.as_str()
                                        ))
                                    })
                                    .collect::<Vec<_>>()
                                    .join(" ");
                                ui.add(
                                    egui::Label::new(
                                        egui::RichText::new(label).size(18.0).strong(),
                                    )
                                    .truncate(),
                                )
                                .on_hover_text(name);
                                let stats = row["stars"]
                                    .as_u64()
                                    .map(|stars| format!("   ·   ★ {stars}"))
                                    .unwrap_or_default();
                                ui.weak(format!("{owner}{stats}"));
                                ui.add_space(4.0);
                                ui.allocate_ui(egui::vec2(ui.available_width(), 50.0), |ui| {
                                    let mut job = egui::text::LayoutJob::simple(
                                        detail.to_owned(),
                                        egui::FontId::proportional(14.0),
                                        ui.visuals().text_color(),
                                        ui.available_width(),
                                    );
                                    job.wrap.max_rows = 3;
                                    job.justify = false;
                                    ui.label(job).on_hover_text(detail);
                                });
                            } else {
                                ui.strong(name);
                                ui.add(egui::Label::new(detail).wrap());
                            }
                            if grid {
                                ui.set_min_height(112.0);
                            }
                            ui.add_space(6.0);
                            buttons(ui, row, action);
                        });
                }
            });
            ui.add_space(6.0);
        });
    }
}

pub(super) fn page(app: &mut crate::app::App, ui: &mut egui::Ui) -> bool {
    use crate::model::Action;
    let ctx = ui.ctx().clone();
    let Some(shared) = ctx.data(|d| d.get_temp::<Shared>(id())) else {
        return false;
    };
    let Ok(mut state) = shared.lock() else {
        return true;
    };
    if state.installing() {
        app.actions.retain(|a| {
            !matches!(
                a,
                Action::Open(_) | Action::FocusSearch | Action::Forward | Action::Back
            )
        });
        if state.page["restart"] == true {
            state.page = Value::Null;
            app.actions.push(Action::Quit);
        } else {
            ui.spinner();
            ui.label("Installing…");
        }
        return true;
    }
    if app
        .actions
        .iter()
        .any(|a| matches!(a, Action::Open(_) | Action::FocusSearch | Action::Forward))
    {
        close(&ctx);
        return false;
    }
    let mut back = false;
    app.actions.retain(|a| {
        if matches!(a, Action::Back) {
            back = true;
            false
        } else {
            true
        }
    });
    let mut action = None;
    let prompt = state.page["prompt"] == true && state.pending.is_none();
    egui::Frame::new()
        .inner_margin(egui::Margin::symmetric(18, 8))
        .show(ui, |ui| {
            ui.spacing_mut().button_padding = egui::vec2(10.0, 6.0);
            ui.horizontal(|ui| {
                ui.add(
                    egui::Image::new(egui::include_image!("aquatune.png"))
                        .fit_to_exact_size(egui::vec2(32.0, 32.0)),
                )
                .on_hover_text("AquaTune Marketplace");
                ui.heading(egui::RichText::new("Marketplace").size(25.0).strong());
                if ui.available_width() > 170.0 {
                    ui.weak("AquaTune");
                }
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if ui.button("Back").clicked() {
                        back = true;
                    }
                });
            });
            ui.add_space(8.0);
            ui.horizontal_wrapped(|ui| {
                for (kind, label) in [
                    ("extension", "Extensions"),
                    ("theme", "Themes"),
                    ("installed", "Installed"),
                ] {
                    if ui.selectable_label(state.kind == kind, label).clicked() {
                        state.kind = kind.to_owned();
                        state.query.clear();
                        state.back.clear();
                        action = Some(if kind == "installed" {
                            json!({"op":"installed"})
                        } else {
                            json!({"op":"search","kind":kind})
                        });
                    }
                }
            });
            if state.kind != "installed" {
                ui.add_space(5.0);
                ui.horizontal(|ui| {
                    let field = ui.add(
                        egui::TextEdit::singleline(&mut state.query)
                            .desired_width((ui.available_width() - 90.0).max(70.0))
                            .hint_text("Search or enter owner/repo"),
                    );
                    if ui.button("Search").clicked()
                        || (field.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter)))
                    {
                        action = Some(json!({"op":"search","query":state.query,"kind":state.kind}));
                    }
                });
            }
            ui.add_space(8.0);
            if state.pending.is_some() {
                ui.horizontal(|ui| {
                    ui.spinner();
                    ui.label("Loading…");
                });
                return;
            }
            let (generation, body) = if prompt {
                let Some((n, v)) = state.back.last() else {
                    return;
                };
                (*n, v)
            } else {
                (state.page_id, &state.page)
            };
            ui.strong(body["title"].as_str().unwrap_or_default());
            ui.add_space(4.0);
            egui::ScrollArea::vertical()
                .id_salt(("aquatune-results", generation))
                .auto_shrink([false, false])
                .show(ui, |ui| {
                    rows(ui, body, body["grid"] == true, &mut action);
                });
        });
    if prompt {
        let response = egui::Modal::new(id().with("confirm")).show(&ctx, |ui| {
            ui.set_width((ctx.content_rect().width() - 56.0).clamp(245.0, 560.0));
            ui.heading("Download complete");
            ui.add_space(8.0);
            egui::ScrollArea::vertical()
                .max_height((ctx.content_rect().height() - 145.0).max(135.0))
                .show(ui, |ui| rows(ui, &state.page, false, &mut action));
        });
        if response.should_close() {
            back = true;
        }
    }
    if back && !action.as_ref().is_some_and(|a| a["op"] == "install") {
        if !state.back.is_empty() || prompt || state.page["listing"] == true {
            action = Some(json!({"op":"back"}));
        } else {
            close(&ctx);
            return false;
        }
    }
    if action.as_ref().is_some_and(|a| {
        matches!(
            a["op"].as_str(),
            Some("install" | "installed" | "enable" | "disable" | "theme" | "remove")
        )
    }) {
        state.kind = "installed".to_owned();
        state.back.clear();
    }
    drop(state);
    if let Some(action) = action {
        load(ctx, shared, action);
    }
    true
}

#[test]
fn download_preserves_the_listing_and_search_results() {
    let mut catalog = Catalog {
        page: json!({"kind":"theme","query":"sea","rows":[{"name":"owner/coast"}]}),
        page_id: 7,
        ..Catalog::default()
    };
    catalog.remember();
    catalog.page = json!({"listing":true,"title":"owner/coast"});
    catalog.page_id = 8;
    catalog.remember();
    catalog.page = json!({"prompt":true});
    assert!(catalog.go_back());
    assert_eq!(catalog.page["title"], "owner/coast");
    assert_eq!(catalog.page_id, 8);
    assert!(catalog.go_back());
    assert_eq!(catalog.page["rows"][0]["name"], "owner/coast");
    assert_eq!(catalog.query, "sea");
    assert_eq!(catalog.page_id, 7);
    assert!(!catalog.go_back());
}
