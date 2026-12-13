(() => {
  const el=id=>document.getElementById(id);
  const data=JSON.parse(el("experiment").textContent);
  const partMap=new Map(data.parts.map(p=>[p.id,p]));
  const wireMap=new Map(data.wires.map(w=>[w.id,w]));
  const buttons=[...document.querySelectorAll("[data-tab]")];
  const bar=document.querySelector(".bench-bar");
  new ResizeObserver(()=>document.documentElement.style.setProperty("--bench-visible-bar",bar.offsetHeight+"px")).observe(bar);
  const sections={hardware:"hardware",wiring:"workspace",code:"code",run:"run"};
  for(const panel of document.querySelectorAll("[data-workbench-panel]"))sections[panel.dataset.workbenchPanel]=panel.id;
  let activePart="",activeWire="",stage=null,assembly=null,activeFile=null;
  function node(tag,text,cls){
    const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n;
  }
  function action(parent,text,callback) {
    const b=node("button",text);b.type="button";b.addEventListener("click",callback);parent.append(b);return b;
  }
  function tab(name){
    for(const b of buttons) {if(b.dataset.tab===name)b.setAttribute("aria-current","page");else b.removeAttribute("aria-current");}
    for(const [key,id] of Object.entries(sections))el(id).hidden=key!==name;
    if(name==="code" && !el("source").scrollTop && activeFile?.stops?.length)requestAnimationFrame(()=>focusLine(activeFile.stops[0].line));
    if(name==="wiring")requestAnimationFrame(()=>stage?.resize());
  }
  for(const b of buttons)b.addEventListener("click",()=>tab(b.dataset.tab));
  const partButtons=new Map(),wireButtons=new Map();
  let updateStep=()=>{}, exitSteps=()=>{}, walkthrough=null;
  const placement=node("p","","bench-wiring-note");
  placement.hidden=true;el("part-list").after(placement);
  function focus(w,wire){
    const b=wireButtons.get(w.id);
    return BenchWireFocus.mode(w.id,w.from?.[0],w.to?.[0],wire,activePart,b.dataset.fromBoard,b.dataset.toBoard);
  }
  function select(){
    for(const [id,b] of partButtons)b.setAttribute("aria-pressed",id===activePart&&!activeWire);
    for(const w of data.wires){
      const b=wireButtons.get(w.id);
      b.hidden=focus(w,"")==="muted";
      b.setAttribute("aria-pressed",w.id===activeWire);
      b.dataset.focus=focus(w,activeWire);
      const tint=stage?.wireColor(w.id,b.dataset.focus==="focus");
      if(tint)b.firstElementChild.style.background=tint;
    }
    stage?.selection(activePart,activeWire,walkthrough);
  }
  function clearSelection(){activePart="";activeWire="";select();}
  function choosePart(id,toggle=true){
    activePart=toggle&&activePart===id&&!activeWire?"":id;activeWire="";select();
  }
  function chooseWire(id){
    const w=wireMap.get(id);
    if(focus(w,"")==="muted")activePart="";
    activeWire=id;select();
  }
  function inspectorLabel(tag, text) {
    const label = node(tag);
    setInspectorText(label, text);
    return label;
  }
  function setInspectorText(element, text) {
    for (const run of text.split(/([A-Za-z0-9]+(?:[-./_][A-Za-z0-9]+)*[+-]?)/)) {
      if (/^[A-Za-z0-9]/.test(run)) {
        const span = document.createElement("span");
        span.className = "pin-token";
        span.textContent = run;
        element.append(span);
      } else if (run) {
        element.append(run);
      }
    }
  }
  for(const p of data.parts){
    const b=action(el("part-list"),"",()=>choosePart(p.id));partButtons.set(p.id,b);
    setInspectorText(b,p.name);
    if(p.type)b.append(inspectorLabel("small",p.type));
  }
  try{assembly=makeAssembly(BenchParts,data);}
  catch(error){console.error(error);}
  const defaultColors={power:"#d7654e",ground:"#6d7778",clock:"#71a6cc",data:"#65a89a",signal:"#dba64e"};
  function endpoint(end){if(!end)return "待核对";const p=partMap.get(end[0]);return (p?.short || p?.id || end[0])+" "+end[1];}
  const feeds=data.wires.filter(w=>w.from?.[0]==="bench-psu");
  const remaining=data.wires.filter(w=>w.from?.[0]!=="bench-psu");
  for(const w of [...feeds,...remaining]){
    const b=action(el("wire-list"),"",()=>chooseWire(w.id));wireButtons.set(w.id,b);b.dataset.wireId=w.id;
    const line=node("i");line.style.background=assembly?.routes?.[w.id]?.color || defaultColors[w.kind] || "#aa87bc";
    const ends=endpoint(w.from)+" → "+endpoint(w.to);
    b.append(line,inspectorLabel("b",w.name),inspectorLabel("small",w.status==="pending"?ends+" · 待核对":ends));
    b.append(node("span","","socket-pair"));
    b.title=[ends,w.note].filter(Boolean).join(" · ");
  }
  try{
    if(!assembly)throw Error("No valid assembly factory");
    stage=startPhysicalBench(data,assembly,{
      part:id=>{exitSteps();choosePart(id,false);},wire:id=>{exitSteps();chooseWire(id);},clear:()=>{exitSteps();clearSelection();},
      placement(text,turn){placement.textContent=text;placement.hidden=!text;placement.dataset.quarterTurns=turn;updateStep();},
      sockets(id,from,to,fromBoard,toBoard){
        const row=wireButtons.get(id);
        if(!row)return;
        Object.assign(row.dataset,{fromSocket:from,toSocket:to,fromBoard,toBoard});
        const wire=wireMap.get(id);
        const label=from||to?(from || endpoint(wire.from))+" → "+(to || endpoint(wire.to)):"";
        const detail=row.lastElementChild;
        if(detail.textContent!==label)detail.textContent=label;
        updateStep();
      }
    });
  }catch(error){
    console.error(error);
    const msg=el("render-note");msg.hidden=false;
    msg.dataset.reason=error.message;
    msg.textContent="三维视图未能启动，可在「元件与接法」核对端子。";
    el("reset").disabled=true;
  }
  function followWireLink(){
    const id=new URLSearchParams(location.hash.slice(1)).get("wire");
    if(id && wireButtons.has(id)){exitSteps();tab("wiring");chooseWire(id);}
  }
  window.addEventListener("hashchange",followWireLink);
  select();followWireLink();
  el("reset").onclick=()=>{exitSteps();activeWire="";activePart="";stage?.reset();select();};
  el("panel").addEventListener("click",event=>{
    if(event.target.closest("#bench-walk")||!event.target.closest("button")||!el("panel").classList.contains("open"))return;
    el("panel").classList.remove("open");el("mobile-panel").setAttribute("aria-expanded","false");
    el("mobile-panel").focus({preventScroll:true});
  });
  el("mobile-panel").onclick=()=>{
    el("mobile-panel").setAttribute("aria-expanded",el("panel").classList.toggle("open"));
  };
  function updateFull(){
    el("fullscreen").textContent=document.fullscreenElement || el("workspace").classList.contains("is-expanded")?"退出全屏":"全屏";
  }
  el("fullscreen").onclick=async()=>{
    const surface=el("workspace");
    if(surface.classList.contains("is-expanded"))surface.classList.remove("is-expanded");
    else if(document.fullscreenElement)await document.exitFullscreen();
    else {try {await surface.requestFullscreen();}catch{surface.classList.add("is-expanded");}}
    updateFull();
  };
  document.addEventListener("fullscreenchange",updateFull);
  document.addEventListener("keydown",e=>{
    if(e.key!=="Escape"||el("workspace").hidden)return;
    if(el("workspace").classList.contains("is-expanded")){el("workspace").classList.remove("is-expanded");updateFull();return;}
    exitSteps();clearSelection();
  });
  if(stage){
    const panel=el("panel"), walk=node("div");
    walk.id="bench-walk";panel.querySelector("h2").after(walk);
    const boards=new Set(data.breadboards.map(b=>b.id));
    const pieces=data.parts.filter(p=>!p.onboard && !boards.has(p.id) && p.id!=="bench-psu");
    const controller=data.electrical?.controller||data.firmwareBuild?.part||data.flash?.part;
    pieces.sort((a,b)=>Number(b.id===controller)-Number(a.id===controller));
    const group=w=>w.from[0]==="bench-psu"?3:w.kind==="ground"?0:w.kind==="power"?2:1;
    const wires=data.wires.filter(w=>w.status==="confirmed").sort((a,b)=>group(a)-group(b));
    const boardText=data.breadboards.map(b=>b.id+" · "+b.spec.model+
      (b.removeRailSide?"，拆下靠 "+b.removeRailSide+" 行的电源轨":"")).join("。");
    function locationText(end,socket){
      if(!socket)return endpoint(end);
      const rail=/ ([AJ])([+-])(?:·(\d+))?#(\d+)$/.exec(socket);
      if(rail){
        const [,side,sign,segment,number]=rail;
        return socket+"  ·  靠 "+side+" 行的"+(sign==="+"?"红色正轨":"蓝色负轨")+
          (segment?"第 "+segment+" 段":"")+"，段内第 "+number+" 孔";
      }
      return endpoint(end)+"  ·  "+socket;
    }
    const slides=[
      {title:"断电，摆好面包板",hint:"拔下 USB 和外部供电。先摆板、插元件，暂时不用接线。对齐板上的字母和数字，按图让拼板边缘贴齐。B3 表示 B 行第 3 列。",detail:boardText},
      ...pieces.map(part=>({part,title:"插入"+part.name,hint:part.mountHint||"按图核对接口方向和首脚，整排针同时入孔。位置不合时先停下，不要硬压。"})),
      ...wires.map((wire,i)=>({wire,wireCount:i+1,title:wire.name,hint:wire.from[0]==="bench-psu"?"保持电源关闭，核对电压、正负极和轨段。":
        boards.has(wire.from[0])||boards.has(wire.to[0])?
        "从数字 1 那端数各段，再从该段第一个孔开始数。只数孔，跳过空隙。改线前断电。":
        "两端都插入图中标出的空孔。不要和元件针脚挤在同一个孔里。"})),
      {title:"通电前再看一遍",hint:"确认没有插错一排，电源轨没有混接，地线和跨段跳线齐全。切换供电前先断电。",detail:
        data.hardwareVerification?.legacyElectrical?"旧项目没有完整电流记录。请按实物复核电平和电源余量，再按下载口说明切换供电。":
        data.flash?.usb||data.run?.steps?.[0]||"按本项目的供电说明检查。"}
    ];
    const start=action(walk,"带我搭建",()=>show(0));start.id="walk-start";
    start.append(node("small",pieces.length+" 件 · "+wires.length+" 根线  →"));
    const card=node("section");card.id="walk-card";card.hidden=true;
    const head=node("div",null,"walk-head"), count=node("span");
    head.append(count);action(head,"退出",()=>{exitSteps();clearSelection();start.focus();});
    const bar=node("progress");bar.max=slides.length;bar.setAttribute("aria-label","搭建进度");
    const body=node("div");body.setAttribute("aria-live","polite");
    const title=node("strong"),detail=node("div",null,"walk-detail"), hint=node("p");
    body.append(title,detail,hint);
    const foot=node("div",null,"walk-foot");
    const prev=action(foot,"上一步",()=>show(index-1)),next=action(foot,"下一步",()=>{
      if(index+1<slides.length){show(index+1);return;}
      exitSteps();clearSelection();panel.classList.remove("open");el("mobile-panel").setAttribute("aria-expanded","false");
      if(buttons.some(b=>b.dataset.tab==="run")){
        if(document.fullscreenElement)document.exitFullscreen().catch(()=>{});
        el("workspace").classList.remove("is-expanded");tab("run");window.scrollTo(0,0);
      }
    });
    prev.id="walk-prev";next.id="walk-next";card.append(head,bar,body,foot);walk.append(card);
    let index=-1;
    exitSteps=()=>{
      index=-1;walkthrough=null;panel.classList.remove("walking");start.hidden=false;card.hidden=true;
    };
    updateStep=()=>{
      const s=slides[index];if(!s)return;
      if(s.wire){
        const w=s.wire,b=wireButtons.get(w.id);
        detail.textContent="一端　"+locationText(w.from,b.dataset.fromSocket)+"\n另一端　"+locationText(w.to,b.dataset.toSocket);
      }else detail.textContent=s.part?placement.textContent:s.detail;
    };
    function show(n){
      index=n;const s=slides[n];
      panel.classList.add("walking");card.hidden=false;start.hidden=true;
      card.dataset.wire=s.wire?.id||"";card.dataset.part=s.part?.id||"";
      // Reconstruct the current assembly on both forward and backward navigation.
      walkthrough=null;
      if(n<slides.length-1){
        const parts=new Set(boards);
        for(const part of pieces.slice(0,n))parts.add(part.id);
        const leads=wires.slice(0,s.wireCount??0);
        if(leads.some(w=>w.from[0]==="bench-psu"))parts.add("bench-psu");
        walkthrough={parts,wires:new Set(leads.map(w=>w.id))};
      }
      activePart=s.part?.id||"";activeWire=s.wire?.id||"";select();
      count.textContent="第 "+(n+1)+" / "+slides.length+" 步";bar.value=n+1;
      title.textContent=s.title;hint.textContent=s.hint;updateStep();
      prev.disabled=n===0;next.textContent=n+1===slides.length?(data.flash?"查看烧录步骤":"完成核对"):"下一步";
      panel.scrollTop=0;
    }
  }
  if(el("method")){
    el("method").textContent=data.run?.method || "验证";
    for(const step of data.run?.steps || [])el("steps").append(node("li",step));
    const progress=el("test-progress"),checks=el("checks");
    if(data.flash && data.hardwareVerification?.legacyElectrical){
      el("flash-open").before(node("p","旧版接线记录 · 请先复核供电余量和信号电平。","bench-caution"));
    }
    function showProgress(){
      if(!progress)return;
      const n=checks.querySelectorAll("input:checked").length;
      progress.textContent=data.checks.length?"按实物结果勾选 · "+n+" / "+data.checks.length+" 项符合预期":"暂无实物自检记录";
    }
    for(const c of data.checks){
      const a=node("article"),label=node("label"),box=node("input");box.type="checkbox";
      box.addEventListener("change",showProgress);
      label.append(box,node("strong",c.action));a.append(label,node("p",c.expect));
      if(c.ifFailed){const help=node("details");help.append(node("summary","结果不一样？"),node("p",c.ifFailed));a.append(help);}
      checks.append(a);
    }
    showProgress();
    window.addEventListener("bench-verified",()=>{
      for(const box of checks.querySelectorAll("input"))box.checked=false;
      showProgress();el("bench-self-test")?.scrollIntoView({block:"nearest"});
    });
  }
  const keywords=new Set(("if else for while return def import from class True False None const let function var void bool int float constexpr unsigned long char static struct include define true false try except with break continue").split(" "));
  function highlight(row,line){
    const pieces=line.match(/\/\/.*|#\s.*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|0x[0-9a-f]+|\b\d+(?:\.\d+)?\b|[a-z_]\w*|./gi) || [];
    for(const word of pieces){
      let cls="";
      if(word.startsWith("//")||/^#\s/.test(word))cls="com";
      else if(/^["']/.test(word))cls="str";
      else if(/^\d/.test(word))cls="num";
      else if(keywords.has(word))cls="kw";
      if(cls)row.append(node("span",word,cls));else row.append(document.createTextNode(word));
    }
  }
  const fileButtons=new Map();
  function focusLine(line) {
    const src=el("source"), row=src.children[line-1];
    if(!row)return;
    src.querySelector(".active")?.classList.remove("active");
    row.classList.add("active");
    if(src.clientHeight)src.scrollTop+=row.getBoundingClientRect().top-src.getBoundingClientRect().top-src.clientHeight*.3;
  }
  function openFile(file) {
    activeFile=file;
    const group=fileButtons.get(file.path)?.closest("details");if(group)group.open=true;
    for(const [path,b] of fileButtons)b.setAttribute("aria-pressed",path===file.path);
    el("file-head").firstElementChild.textContent=file.path;
    const src=el("source");src.replaceChildren();el("guide").replaceChildren(node("h2",file.guideTitle || file.label || "代码导读"),node("p",file.role));
    const lines=file.text.split("\n");if(lines.length && !lines.at(-1))lines.pop();
    el("file-lines").textContent=lines.length+" 行";
    lines.forEach((line,i)=>{
      const row=node("span",null,"row"),num=node("span",String(i+1),"ln");
      num.setAttribute("aria-hidden","true");row.append(num);highlight(row,line);src.append(row);
    });
    src.scrollTop=0;
    for(const stop of file.stops || []){
      const jump=action(el("guide"),"",()=>focusLine(stop.line));
      jump.className="stop";jump.append(node("strong",stop.label || stop.note),node("small","L"+stop.line));
      if(stop.label)el("guide").append(node("p",stop.note));
      if(stop.wire)action(el("guide"),"查看接线 "+stop.wire,()=>{tab("wiring");chooseWire(stop.wire);});
    }
    if(file.stops?.length)focusLine(file.stops[0].line);
    if(file.related?.length)el("guide").append(node("h3","关联文件"));
    for(const related of file.related || [])action(el("guide"),related,()=>openFile(data.files.find(f=>f.path===related))).className="related";
  }
  const tree=el("file-list");
  const more=node("details");more.append(node("summary","其他源码与配置"));
  for(const f of data.files){
    const b=action(f.secondary?more:tree,"",()=>openFile(f));
    if(f.label)b.append(node("strong",f.label));
    b.append(node("small",f.path.split("/").pop())); b.title=f.path;
    fileButtons.set(f.path,b);
  }
  if(more.children.length>1)tree.append(more);
  if(data.files.length)openFile(data.files[0]);
  el("file-head").lastElementChild.onclick=()=>{
    if(!activeFile)return;
    const a=node("a");a.download=activeFile.path.split("/").pop();
    const url=URL.createObjectURL(new Blob([activeFile.text],{type:"text/plain;charset=utf-8"}));
    a.href=url;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
  };
})();
