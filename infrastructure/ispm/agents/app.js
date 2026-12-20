"use strict";
const el = id => document.getElementById(id);
const token = document.querySelector("meta[name=lab-token]").content;
const descriptions = {
  finance: "Compare two quarters or read the latest report. The employee and the assistant both need Finance access.",
  hr: "Use a local delegation to read your own profile or calculate your remaining leave.",
  shadow: "Test a workload missing from the approved catalog. The first attempted tool call creates a finding."
};
const modes = {finance:"Role check", hr:"Delegated read", shadow:"Unregistered"};
let selected = "finance";
let state;

function add(parent, tag, text, cls=""){
  const child = document.createElement(tag);
  child.textContent = text;
  child.className = cls;
  parent.append(child);
  return child;
}
function tone(result){
  if(["Denied", "Shadow agent", "Registry blocked"].includes(result)) return "red";
  if(["Potential shadow", "Clarify"].includes(result)) return "amber";
  if(["Allowed", "Within policy", "Contained"].includes(result)) return "green";
  return "";
}
function outcome(result, message, steps=[]){
  const area = el("outcome");
  area.replaceChildren();
  area.dataset.tone = tone(result);
  add(area, "strong", result);
  add(area, "p", message);
  if(steps.length) add(area, "small", steps.join(" → "));
}
function draw(response=null){
  const person = el("person").value;
  const agent = state.agents[selected];
  el("agents").replaceChildren();
  for(const [key, a] of Object.entries(state.agents)){
    const card = add(el("agents"), "button", "");
    card.id = key;
    card.setAttribute("aria-pressed", String(key===selected));
    const icon = add(card, "span", {finance:"€",hr:"H",shadow:"?"}[key], "icon");
    icon.setAttribute("aria-hidden", "true");
    const text = add(card, "span", "");
    add(text, "b", a.name);
    add(text, "small", modes[key]);
    card.onclick = ()=>{ selected=key; draw(); };
  }
  el("name").textContent = agent.name;
  el("description").textContent = descriptions[selected];
  if(!response) el("goal").value = agent.prompts[0];
  el("suggestions").replaceChildren();
  for(const goal of agent.prompts){
    const option = add(el("suggestions"), "button", goal);
    option.onclick = ()=>{ el("goal").value=goal; el("goal").focus(); };
  }
  el("status").textContent = agent.status;
  el("status").dataset.tone = tone(agent.status);
  el("policy").replaceChildren();
  const controls = agent.controls[person];
  const fields = {"Owner":agent.owner, "Approved scope":agent.allowed, "Agent access":agent.access};
  if(agent.registry) fields["Okta · last check"] = agent.registry;
  if(state.okta || state.ispm){
    el("boundary").textContent = (state.okta ? "Okta registration required for Finance and HR" : "Local agent decisions")
      + (state.ispm ? " · ISPM receiver enabled" : "") + " · Employees and delegation simulated";
  }
  if(state.ispm){
    el("ispm").hidden = false;
    el("delivery").textContent = state.ispm.received
      ? "Authenticated delivery received. Test and unrelated events may be filtered. No automatic changes."
      : "Receiver ready. No authenticated delivery yet.";
    el("issues").replaceChildren();
    for(const entry of state.ispm.issues){
      const label = entry.agent ? state.agents[entry.agent].name : "Unlinked";
      add(el("issues"),"p",[entry.received,entry.kind,entry.severity,label].join(" · "));
    }
  }
  if(selected==="hr") fields["Your delegation"] = controls.revoke ? "Active" : "Inactive";
  for(const [name,value] of Object.entries(fields)){
    const row = add(el("policy"), "div", "");
    add(row, "dt", name);
    add(row, "dd", value==="-" ? "None" : value);
  }
  el("controls").replaceChildren();
  for(const [key,label] of Object.entries(controls)){
    add(el("controls"), "button", label).onclick = ()=>send(key);
  }
  el("hint").textContent = {
    finance:"Switch employees to check how the Finance role affects the same request.",
    hr:"The delegation applies only to the selected employee. A directory request is always denied.",
    shadow:"A blocked attempt starts a review. Confirm the decision before disabling the workload."
  }[selected];
  if(response) outcome(response.result, response.message, response.steps);
  else outcome("Ready", "Run the suggested request or type a short question in English.");
  el("counts").textContent = state.observed+" workloads in the inventory · Latest 50 actions · UTC";
  el("events").replaceChildren();
  if(!state.events.length) add(el("events"), "p", "Run a request to see the access check here.");
  for(const event of state.events){
    const row = add(el("events"), "div", "", "event");
    add(row, "span", event.time);
    add(row, "b", event.agent);
    add(row, "span", event.person);
    add(row, "span", event.steps.join(" → ") || "No tool selected");
    add(row, "span", event.result, "tag").dataset.tone = tone(event.result);
  }
}
function busy(value){
  document.querySelectorAll("button,input,select").forEach(field=>{field.disabled=value;});
}
async function send(action){
  const payload = action==="reset" ? {action} :
    {agent:selected,person:el("person").value,action,goal:action==="ask"?el("goal").value:""};
  busy(true);
  try{
    const reply = await fetch("/act", {method:"POST",headers:{"X-Lab-Token":token,"Content-Type":"application/json"},
      body:JSON.stringify(payload)});
    if(!reply.ok) throw Error();
    const data = await reply.json();
    state = data.state;
    if(action==="reset"){ selected="finance"; el("person").value="alex"; }
    draw(data.response);
  }catch{
    outcome("Request unavailable", "Refresh to check the session and try again.");
  }finally{ busy(false); }
}
async function init(){
  busy(true);
  try{
    const reply = await fetch("/state");
    if(!reply.ok) throw Error();
    state = await reply.json();
    for(const [key,label] of Object.entries(state.people)) add(el("person"),"option",label).value=key;
    el("refresh").onclick = ()=>location.reload();
    el("person").onchange = ()=>draw();
    el("request").onsubmit = event=>{event.preventDefault(); send("ask");};
    el("reset").onclick = ()=>{if(confirm("Clear all local decisions and start over?")) send("reset");};
    draw();
    busy(false);
  }catch{
    outcome("Connection unavailable", "Check the local Python process and reload this page.");
  }
}
init();
