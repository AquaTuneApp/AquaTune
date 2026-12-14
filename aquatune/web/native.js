// SPDX-License-Identifier: GPL-3.0-only
// Minimal UI surface for the native companion. No browser, file or network APIs.
globalThis.window = globalThis;
globalThis.parent = globalThis;
globalThis.navigator = {platform:hostPlatform,userAgent:"AquaTune",language:"en-US"};
globalThis.location = {href:"https://open.spotify.com/",pathname:"/"};
globalThis.addEventListener = (name,fn) => document.addEventListener(name,fn);
const events = {}, timers = new Map(), output = [];
let timerId = 0, dirty = false;
globalThis.console = {log(){}, warn(){}, error(e){globalThis.errorMessage=String(e)}};
class Event { constructor(type) { this.type = type; } }
class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.style = {setProperty(k,v){this[k]=v;}}; this.classList = {add(){},remove(){},toggle(){}}; this.dataset = {}; this.attributes = {}; this.textContent = ""; }
  append(...nodes) {
    for (const child of nodes) {
      if (!(child instanceof Node)) continue;
      child.remove();
      child.parentNode = this;
      this.children.push(child);
    }
  }
  appendChild(child) { this.append(child); return child; }
  replaceChildren(...children) { this.children = []; this.append(...children); }
  remove() {
    if (this.parentNode) this.parentNode.children = this.parentNode.children.filter(c => c !== this);
    this.parentNode = null;
  }
  setAttribute(k,v) { this.attributes[k] = String(v); }
  getAttribute(k) { return this.attributes[k]; }
  addEventListener(k, fn) { if (k !== "click" || !this.onclick) this["on"+k] = fn; }
  click() { if (!this.disabled) this.onclick?.({target:this}); }
  closest() { return null; }
  showModal() { this.open = true; }
  close() { this.open = false; }
  querySelector() { return null; }
  querySelectorAll() { return []; }
}
const document = {body:new Node("body"),head:new Node("head"),createElement:tag=>new Node(tag),
  addEventListener:(k,fn) => (events[k] ||= []).push(fn),getElementById:()=>null,
  querySelector:()=>null,querySelectorAll:()=>[]};
const observers = new Set();
class MutationObserver {
  constructor(fn){ this.fn=fn; }
  observe(target){ if (target) observers.add(this); }
  disconnect(){ observers.delete(this); }
}
Object.assign(globalThis, {document, Event, Node, MutationObserver});
const volumeBar = document.createElement("div");
document.querySelector = s => s.includes("volume-bar") ? volumeBar : null;
function schedule(fn, ms, repeat, args) {
  const interval = Math.max(50,Number(ms)||0);
  timers.set(++timerId,{fn,args,repeat,interval,next:Date.now()+interval});
  return timerId;
}
const setTimeout=(fn,ms,...args)=>schedule(fn,ms,false,args);
const setInterval=(fn,ms,...args)=>schedule(fn,ms,true,args);
const clearInterval=id=>timers.delete(id), clearTimeout=clearInterval;
const memory = new Map(Object.entries(initialStorage));
const localStorage = {getItem:k=>memory.get(String(k))??null,
  setItem(k,v){ memory.set(String(k),String(v)); dirty=true; },
  removeItem(k){ memory.delete(String(k)); dirty=true; }};
Object.assign(globalThis,{setInterval,setTimeout,clearInterval,clearTimeout,localStorage});
const errors = [];
const update = AquaTuneBridge({initial:initialPlayer,config:initialConfig,root:document.body,storage:localStorage,
  onError:message => { if (errors.length < 8) errors.push(message.slice(0,240)); },
  client:"spotifast", mode:"native",
  send:(action,value)=>output.push({action,value})});
let controls=[], version=0, track;
function step(state,selection) {
  const volumeChanged = state.volume !== Spicetify.Player.getVolume();
  update(state);
  if (volumeChanged) for (const observer of observers) observer.fn([{target:volumeBar,type:"attributes"}]);
  for (const [id,t] of Array.from(timers)) {
    if (Date.now() < t.next) continue;
    if (t.repeat) t.next=Date.now()+t.interval;
    else timers.delete(id);
    t.fn(...t.args);
  }
  let stale;
  if (selection !== null) {
    const {actions} = collect();
    const selected = actions.find(action => action.id === selection);
    if (!selected) stale = "Controls changed. Choose an action again.";
    else if (output.length) stale = "Playback changed. Choose an action again.";
    else selected.click();
  }
  const {actions, notes} = collect();
  if (stale) notes.unshift(stale);
  const result = {commands:output.splice(0,output.length).slice(0,8),labels:actions.map(a => a.label),
    controls:actions.map(a => a.id), note:notes.join(" · ").slice(0,320)};
  if (errors.length) result.errors = errors.splice(0);
  if (dirty) { result.storage=Object.fromEntries(memory); dirty=false; }
  return JSON.stringify(result);
}
function collect() {
  const actions=[], notes=[];
  function visit(n) {
    if (n.tag === "style" || n.tag === "script") return;
    if (n.tag === "dialog" && !n.open) return;
    if (n.tag === "button" && !n.disabled) {
      actions.push({node:n, fn:n.onclick, label:String(n.textContent||n.title||"Action").slice(0,80),
        click:()=>n.click()});
    } else if (n.textContent) notes.push(String(n.textContent).slice(0,200));
    for (const child of n.children) visit(child);
  }
  visit(document.body);
  if (volumeBar.children.length) notes.push("Volume " + Math.round(Spicetify.Player.getVolume()*100) + "%");
  for (const [name,fn] of Spicetify.Mousetrap.bindings) {
    actions.push({label:name,fn,click:()=>fn({key:name,keyCode:String(name).charCodeAt(0),preventDefault(){}},name)});
  }
  actions.splice(64);
  const uri = Spicetify.Player.data?.item.uri;
  if (track !== uri || controls.length !== actions.length || actions.some(({node,fn,label}, i) =>
    node !== controls[i].node || fn !== controls[i].fn || label !== controls[i].label)) version++;
  track = uri;
  actions.forEach((a,i) => a.id = controlSession + ":" + version + ":" + i);
  controls = actions;
  return {actions, notes};
}
