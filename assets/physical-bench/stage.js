function startPhysicalBench(experiment, assembly, ui) {
  const T = BenchThree;
  const canvas = document.getElementById("bench-canvas"), frame = canvas.parentElement;
  const renderer = new T.WebGLRenderer({canvas, antialias:true, alpha:false});
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.8));
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = T.PCFSoftShadowMap;
  const scene=new T.Scene(), paper=new T.Color(0xefeee7);
  scene.background=paper;
  const camera=new T.PerspectiveCamera(38,1,.3,2500);
  const controls=new T.OrbitControls(camera,canvas);
  controls.maxPolarAngle=Math.PI*.485; controls.minDistance=22;controls.maxDistance=650;
  controls.enableDamping=false; controls.enablePan=true;
  scene.add(new T.HemisphereLight(0xfffcf5,0xb0ada1,2.0));
  const lamp=new T.DirectionalLight(0xfff5e9,2.05);
  lamp.position.set(-55,110,55); lamp.castShadow=true; lamp.shadow.mapSize.set(2048,2048);
  Object.assign(lamp.shadow.camera,{left:-110,right:110,top:90,bottom:-90,near:1,far:320});
  lamp.shadow.bias=-.0003;lamp.shadow.normalBias=.075;scene.add(lamp);
  const fill=new T.DirectionalLight(0xe4edff,.9);fill.position.set(45,55,-60);scene.add(fill);
  const floor=new T.Mesh(new T.PlaneGeometry(1400,1400),new T.ShadowMaterial({color:0x39342b,opacity:.18}));
  floor.rotation.x=-Math.PI/2;floor.receiveShadow=true;scene.add(floor);

  function assert(ok, message) { if (!ok) throw Error(message); }
  const parts={...assembly.parts}, boards=new Map();
  const names=new Map(experiment.parts.map(p=>[p.id,p.short || p.name]));
  let left=Infinity;
  for(const {id,x,z,spec} of experiment.breadboards){
    assert(!parts[id],id+" is reserved for the actual carrier");
    const {mesh,deck,holes,rails}=makeBreadboard(spec);
    function world(h){return {...h,x:h.x+x,z:h.z+z,board:id,deck,key:id+"/"+h.address};}
    const field=holes.map(h=>({...world(h),strip:id+"/"+h.bank+"/"+h.column}));
    for(const [rail,sockets] of rails)rails.set(rail,sockets.map(world));
    const [width,depth]=spec.sizeMm;
    boards.set(id,{holes:field,rails,deck,x,z,width,depth});
    parts[id]={mesh,at:[x,0,z],fixed:true,pins:{}};
    left=Math.min(left,x-width/2);
  }
  const sourceId="bench-psu";
  assert(!parts[sourceId],"the external power symbol is provided by the workbench");
  const supply=new T.Group(), supplyPins={};
  const {box,label,material}=BenchParts;
  // A schematic terminal block, deliberately independent of any retail enclosure.
  box(supply,0,2.5,0,24,5,31,material(0x303430),.9);
  label(supply,"外部电源",0,5.04,-11.4,17,4.3,"#fff7e0",0,true);
  for(const [i,[pin,color]] of [["5V",0xb65a49],["3.3V",0xda9f50],["GND",0x626763]].entries()){
    const z=-5+i*7;
    label(supply,pin,-4.8,5.04,z,pin.length*1.85+1.1,3.5,"#fff7e0",0,true);
    box(supply,6,5.9,z,5.6,1.8,4.7,material(color),.35);
    box(supply,6,6.82,z,1.6,.1,1.6,material(0x242824));
    supplyPins[pin]=[6,6.87+4.1,z];
  }
  if(experiment.parts.some(part=>part.id===sourceId)){
    const depths=experiment.breadboards.map(board=>board.z);
    parts[sourceId]={mesh:supply,at:[left-19,0,(Math.min(...depths)+Math.max(...depths))/2],pins:supplyPins};
  }
  const connected=new Set();
  for(const id of Object.keys(parts))assert(names.has(id),"未登记的装配件 "+id);
  for(const wire of experiment.wires){
    if(wire.status==="confirmed")for(const end of [wire.from,wire.to])connected.add(JSON.stringify(end));
  }
  for (const part of experiment.parts) {
    const d=parts[part.id];assert(d && d.mesh,"Missing model "+part.id);
    d.mesh.userData.part=part.id; d.mesh.name=part.id;
    if(boards.has(part.id))continue;
    if(part.id!==sourceId){
      assert((part.onboard || null)===(d.parent || null),part.id+" needs its actual host board");
      if(!d.parent){
        if(part.mount)d.mount={...part.mount,pegs:d.mount?.pegs};
        assert(d.mount,part.id+" 必须整组插入面包板，请选择足够大的板或拼板");
        const allowed=d.mount.allowed || [d.mount.board];
        assert(Array.isArray(allowed) && allowed.includes(d.mount.board) && allowed.every(id=>boards.has(id)),
          part.id+" 的插脚必须落在已安装的面包板上");
        const size=part.modelEvidence?.sizeMm;
        assert(size && d.size?.length===2 && d.size.every((v,i)=>Math.abs(v-size[i])<.001),
          part.id+" model footprint must match the sourced dimensions");
        assert(d.mesh.scale.equals(new T.Vector3(1,1,1)),part.id+" model must use native millimetres");
        BenchParts.checkBodyDimensions(d.body || d.mesh, part);
      }
    }
    for(const pin of part.pins){
      const coords=d.pins?.[pin];
      if(coords!==undefined || connected.has(JSON.stringify([part.id,pin]))){
        assert(Array.isArray(coords) && coords.length===3 && coords.every(Number.isFinite),
          part.id+" missing terminal "+pin);
        const positions=part.modelEvidence?.reviewedPinPositions?.[pin];
        if(positions) assert(positions.some(([x,z])=>Math.hypot(x-coords[0],z-coords[2])<.05),
          part.id+" "+pin+" 端子位置与本次图片的针序不同");
      }
    }
  }
  for (const [id,d] of Object.entries(parts)) {
    if (d.parent) {
      assert(parts[d.parent],"Missing parent "+d.parent);
      parts[d.parent].mesh.add(d.mesh);d.mesh.position.fromArray(d.at || [0,0,0]);
    } else {
      scene.add(d.mesh);
      if (d.mount) {
        const site=boards.get(d.mount.board)?.holes.find(h=>h.address===d.mount.at);
        const evidence=experiment.parts.find(p=>p.id===id).modelEvidence;
        const rows=evidence.pinRowsMm;
        assert(Array.isArray(rows) && rows.length,id+" needs the measured or documented pin layout");
        const footprint=[];
        for(const row of rows){
          assert(Array.isArray(row) && row.length===5 && row.every(Number.isFinite) &&
            Number.isInteger(row[4]) && row[4]>0,id+" invalid pin row [startX,startZ,stepX,stepZ,count]");
          const [x,z,dx,dz,count]=row;
          for(let n=0;n<count;n++)footprint.push([x+n*dx,z+n*dz]);
        }
        if(d.mount.pegs){
          assert(d.mount.pegs.length===footprint.length && footprint.every(([x,z],i)=>
            Math.hypot(x-d.mount.pegs[i][0],z-d.mount.pegs[i][1])<.001),id+" pin layout differs from assembly evidence");
        } else d.mount.pegs=footprint;
        assert(site && d.mount.pegs?.length && d.size?.length===2,id+" needs a carrier, footprint and PCB size");
        const turn=d.mount.turn ?? 0;
        assert(Number.isInteger(turn) && turn>=0 && turn<=3,id+" 插板朝向须为整件的四分之一圈");
        d.mesh.rotation.set(0,turn*Math.PI/2,0);
        const [x,z]=d.mount.pegs[0];
        d.firstPeg=new T.Vector3(x,0,z).applyQuaternion(d.mesh.quaternion);
        d.mesh.position.set(site.x-d.firstPeg.x,site.deck,site.z-d.firstPeg.z);
        d.mesh.updateWorldMatrix(true,true);
        const bodyBox=new T.Box3().setFromObject(d.body || d.mesh);
        d.bodyOffset=bodyBox.getCenter(new T.Vector3()).sub(d.mesh.position);
        d.bodySize=bodyBox.getSize(new T.Vector3());
        // Intersect the physical pin inside each socket mouth, just below the board surface.
        const probe=new T.Raycaster(new T.Vector3(),new T.Vector3(1,0,0),0,1.6);
        for(const [px,pz] of d.mount.pegs){
          const point=d.mesh.localToWorld(new T.Vector3(px,0,pz));
          probe.ray.origin.set(point.x-.8,site.deck-.12,point.z);
          assert(probe.intersectObject(d.mesh,true).length,
            id+" 的模型缺少插入孔内的实体针脚");
        }
      } else {
        d.mesh.position.fromArray(d.at || [0,0,0]); d.mesh.rotation.y=d.yaw || 0;
      }
    }
    d.initial=d.mesh.position.clone();d.initialAngle=d.mesh.rotation.y;
  }

  const netParents=new Map();
  function net(key) {
    if (!netParents.has(key)) return key;
    const parent=net(netParents.get(key));netParents.set(key,parent);return parent;
  }
  const pinKey=(id,pin)=>JSON.stringify([id,pin]);
  for (const w of experiment.wires.filter(w=>w.status==="confirmed")) {
    const a=net(pinKey(...w.from)),b=net(pinKey(...w.to));if(a!==b)netParents.set(b,a);
  }
  const distance=(h,x,z)=>(h.x-x)**2+(h.z-z)**2;
  function closest(holes,x,z) {
    return holes.reduce((best,h)=>!best || distance(h,x,z)<distance(best,x,z)?h:best,null);
  }
  function pinPosition(d,coords) {return d.mesh.localToWorld(new T.Vector3(...coords));}
  function bodyRect(d){
    const x=d.mesh.position.x+d.bodyOffset.x,z=d.mesh.position.z+d.bodyOffset.z;
    return [x-d.bodySize.x/2,z-d.bodySize.z/2,x+d.bodySize.x/2,z+d.bodySize.z/2];
  }
  function obstructs(x,z,d,clearance=.45) {
    const [left,top,right,bottom]=bodyRect(d);
    return x>left-clearance && x<right+clearance && z>top-clearance && z<bottom+clearance;
  }
  const mounted=Object.entries(parts).filter(([,d])=>d.mount);
  const support=[...boards.values()].map(b=>[b.x-b.width/2,b.z-b.depth/2,b.x+b.width/2,b.z+b.depth/2]);
  function supported([left,top,right,bottom]){
    const edges=[left,right,...support.flatMap(r=>[r[0],r[2]]).filter(x=>x>left && x<right)].sort((a,b)=>a-b);
    return edges.slice(1).every((edge,i)=>{
      if(edge-edges[i]<.045)return true;
      const x=(edge+edges[i])/2;
      const strips=support.filter(r=>r[0]<=x && x<=r[2]).sort((a,b)=>a[1]-b[1]);
      let covered=top;
      for(const r of strips)if(r[1]<=covered+.045)covered=Math.max(covered,r[3]);
      return covered>=bottom-.045;
    });
  }
  function planConnections() {
    scene.updateMatrixWorld(true);
    const block=new T.Box3().setFromObject(supply);
    for(const b of parts[sourceId] ? boards.values() : []){
      assert(block.max.x<=b.x-b.width/2 || block.min.x>=b.x+b.width/2 ||
             block.max.z<=b.z-b.depth/2 || block.min.z>=b.z+b.depth/2,"电源示意模块须位于面包板外");
    }
    for(const [id,d] of Object.entries(parts)){
      if(!d.parent)continue;
      const host=parts[d.parent], bounds=new T.Box3().setFromObject(d.mesh), mid=bounds.getCenter(new T.Vector3());
      assert(host.mount && obstructs(mid.x,mid.z,host,.045) &&
             supported([bounds.min.x,bounds.min.z,bounds.max.x,bounds.max.z]),
             id+" 必须装在已插板的实际宿主上");
    }
    const used=new Set(),strips=new Map(), pins=new Map();
    for (let index=0;index<mounted.length;index++) {
      const [id,d]=mounted[index],holes=(d.mount.allowed || [d.mount.board]).flatMap(board=>boards.get(board).holes);
      const rect=bodyRect(d);
      assert(supported(rect),id+" 的主体超出面包板，请换大板或拼板");
      for (const [,other] of mounted.slice(0,index)) {
        const otherRect=bodyRect(other);
        assert(rect[0]>=otherRect[2] || rect[2]<=otherRect[0] ||
               rect[1]>=otherRect[3] || rect[3]<=otherRect[1],"PCB overlap");
      }
      for (const [i,[x,z]] of d.mount.pegs.entries()) {
        const point=pinPosition(d,[x,0,z]),h=closest(holes,point.x,point.z);
        assert(h && distance(h,point.x,point.z)<.045**2 && Math.abs(h.deck-point.y)<.045 &&
               !used.has(h.key),id+" footprint off grid or occupied");
        used.add(h.key);
        const terminal=Object.entries(d.pins || {}).find(([,pos])=>Math.hypot(pos[0]-x,pos[2]-z)<.045);
        const key=terminal?pinKey(id,terminal[0]):id+"/peg"+i;
        const wireNet=net(key);
        assert(!strips.has(h.strip)||strips.get(h.strip)===wireNet,id+" conflicts on "+h.strip);
        strips.set(h.strip,wireNet);pins.set(key,h);
      }
    }
    function socketEnd(h,id,pin,deck){
      const socket=id+" "+h.address;
      return {p:new T.Vector3(h.x,deck+4.1,h.z),detail:pin+" · "+socket,mounted:true,socket,board:id};
    }
    function endpoint(end,preferred,other,previous) {
      const [id,pin]=end, d=parts[id], key=pinKey(id,pin);
      const board=boards.get(id);
      if(board){
        const sockets=board.rails.get(pin);
        assert(sockets,id+" missing rail "+pin);
        const [peer,terminal]=other,peerBoard=boards.get(peer);
        const goal=peerBoard && Math.abs(board.x-peerBoard.x)<.01
          ? {x:supply.position.x,z:peerBoard.z}
          : peerBoard || pinPosition(parts[peer],parts[peer].pins[terminal]);
        const free=sockets.filter(h=>!used.has(h.key) && !mounted.some(([,body])=>obstructs(h.x,h.z,body)));
        const h=free.find(s=>id+" "+s.address===previous?.socket) || closest(free,goal.x,goal.z);
        assert(h,id+" "+pin+" has no available power socket");
        used.add(h.key);return socketEnd(h,id,pin,board.deck);
      }
      if(id===sourceId)return {p:pinPosition(d,d.pins[pin]),detail:names.get(id)+" "+pin,mounted:true};
      assert(d.mount,id+" 的外接跳线必须通过面包板，板载器件从所属板的真实端子引出");
      const peg=pins.get(key);assert(peg,id+" missing physical peg for "+pin);
      const owner=peg.board;
      const candidates=boards.get(owner).holes.filter(h=>h.strip===peg.strip && !used.has(h.key) &&
        !mounted.some(([,body])=>obstructs(h.x,h.z,body)));
      const h=candidates.find(h=>h.row===preferred) || closest(candidates,peg.x,peg.z);
      assert(h,"No accessible same-strip socket for "+id+" "+pin);used.add(h.key);
      return socketEnd(h,owner,names.get(id)+" "+pin,boards.get(owner).deck);
    }
    const plan=new Map();
    for (const w of experiment.wires.filter(w=>w.status==="confirmed")) {
      const routing=assembly.routes?.[w.id] || {};
      const last=wiring?.get(w.id);
      plan.set(w.id,{a:endpoint(w.from,routing.fromRow,w.to,last?.a),
                     b:endpoint(w.to,routing.toRow,w.from,last?.b),routing});
    }
    return plan;
  }
  const cables=new T.Group();scene.add(cables);
  const colors={power:"#d7654e",ground:"#6d7778",signal:"#dba64e",clock:"#71a6cc",data:"#65a89a"};
  function color(w){return assembly.routes?.[w.id]?.color || (w.net==="3.3V"?"#c39655":colors[w.kind]) || "#aa87bc";}
  let wiring,selectedWire="",selectedPart="",anchors=[],visibleWires=null;
  const paint=new Map(experiment.wires.map(w=>[w.id,BenchWireFocus.makeJacket(T.MeshStandardMaterial,color(w))]));
  const sleeves=BenchParts.material(0x292d2e,.08,.52),setSleeveStyle=BenchWireFocus.connectorStyler();
  function paintSelection(){
    for(const mesh of cables.children){
      const id=mesh.userData.wire, w=mesh.userData.connection;
      mesh.visible=visibleWires===null||visibleWires.has(id);
      if(!mesh.visible)continue;
      const link=wiring.get(id);
      const mode=BenchWireFocus.mode(id,w.from[0],w.to[0],selectedWire,selectedPart,link.a.board,link.b.board);
      if(mesh.userData.sleeve)setSleeveStyle(mesh,mode==="muted");
      else {mesh.material=paint.get(id)[mode];mesh.castShadow=mode!=="muted";}
    }
    const link=wiring?.get(selectedWire);
    anchors=link?[link.a,link.b]:[];invalidate();
  }
  function applyPlan(next) {
    wiring=next;
    for(const child of [...cables.children]){child.geometry.dispose();cables.remove(child);}
    for(const [id,{a,b,routing}] of next) {
      ui.sockets?.(id,a.socket || "",b.socket || "",a.board || "",b.board || "");
      const w=experiment.wires.find(w=>w.id===id),lift=routing.rise ?? Math.max(6,a.p.distanceTo(b.p)*.32);
      const controlA=a.p.clone().lerp(b.p,.18),controlB=a.p.clone().lerp(b.p,.82);
      const ceiling=Math.max(a.p.y,b.p.y)+lift;
      controlA.y=controlB.y=ceiling;
      controlA.z+=routing.side || 0;controlB.z+=routing.side || 0;
      const curve=new T.CubicBezierCurve3(a.p,controlA,controlB,b.p);
      const wire=new T.Mesh(new T.TubeGeometry(curve,34,.60,8,false),paint.get(id).rest);
      wire.userData.wire=id;wire.userData.connection=w;wire.userData.path=curve.getPoints(24);
      wire.castShadow=true;cables.add(wire);
      for(const end of [a,b]) if(end.mounted){
        const plug=new T.Mesh(new T.BoxGeometry(1.88,4.15,1.88),sleeves);
        plug.position.copy(end.p);plug.position.y-=2.08;plug.userData.wire=id;plug.userData.connection=w;plug.userData.sleeve=true;plug.castShadow=true;cables.add(plug);
      }
    }
    paintSelection();
  }
  const grip=new T.Group();scene.add(grip);
  const move=new T.Mesh(new T.CylinderGeometry(2.9,2.9,.65,24),new T.MeshBasicMaterial({color:0xc39b36,depthTest:false}));
  move.userData.mode="move";move.renderOrder=10;grip.add(move);
  function axisHandle(axis, color) {
    const material=new T.MeshBasicMaterial({color,depthTest:false});
    const shaft=new T.Mesh(new T.CylinderGeometry(.39,.39,3.7,10),material);
    const tip=new T.Mesh(new T.CylinderGeometry(0,1.12,2.5,14),material);
    for(const [piece,offset] of [[shaft,3.7],[tip,6.8]]) {
      piece.position[axis]=offset;
      if(axis==="x")piece.rotation.z=-Math.PI/2;
      else piece.rotation.x=Math.PI/2;
      piece.userData.mode=axis;piece.renderOrder=11;grip.add(piece);
    }
  }
  axisHandle("x",0xbd6557);axisHandle("z",0x548784);
  const turn=new T.Mesh(new T.TorusGeometry(9.1,.5,8,56),new T.MeshBasicMaterial({color:0x428b89,depthTest:false}));
  turn.rotation.x=-Math.PI/2;turn.userData.mode="turn";turn.renderOrder=10;grip.add(turn);grip.visible=false;
  function setGrip() {
    const d=parts[selectedPart];grip.visible=Boolean(d&&!selectedWire&&!d.parent&&!d.fixed);
    let note="";
    if(d?.mount && !selectedWire){
      const rows=experiment.parts.find(p=>p.id===selectedPart).modelEvidence.pinRowsMm;
      const fields=(d.mount.allowed || [d.mount.board]).flatMap(id=>boards.get(id).holes);
      const address=(x,z)=>{
        const point=pinPosition(d,[x,0,z]);
        const h=closest(fields,point.x,point.z);
        return (d.mount.allowed ? h.board+" " : "")+h.address;
      };
      const ranges=rows.map(([x,z,dx,dz,n])=>{
        const first=address(x,z);
        if(n===1)return first;
        const last=address(x+(n-1)*dx,z+(n-1)*dz);
        return first+(n===2?"、":"–")+last;
      });
      note="元件插脚 · "+d.mount.board+" "+ranges.join(" / ");
    }else if(d?.parent && !selectedWire){
      note=experiment.parts.find(p=>p.id===selectedPart).notes || ("板载于 "+names.get(d.parent));
    }
    ui.placement?.(note,d?.mount?.turn || 0);
    if(!grip.visible)return;
    const bounds=new T.Box3().setFromObject(d.mesh);bounds.getCenter(grip.position);
    grip.position.y=bounds.max.y+1.7;turn.visible=!d.mount;
  }
  const markers=[...frame.querySelectorAll(".terminal-label")];
  function markersToScreen(){
    let previous=null;
    const width=frame.clientWidth,height=frame.clientHeight;
    markers.forEach((el,i)=>{
      if(!anchors[i]){el.hidden=true;return;}
      const pos=anchors[i].p.clone().project(camera);
      el.hidden=pos.z< -1||pos.z>1||Math.abs(pos.x)>1||Math.abs(pos.y)>1;
      if(el.hidden)return;
      el.textContent=anchors[i].detail;
      const w=el.offsetWidth,h=el.offsetHeight,px=(pos.x+1)*width/2,py=(1-pos.y)*height/2;
      const x=T.MathUtils.clamp(px+8,4,Math.max(4,width-w-5));
      const clampY=y=>T.MathUtils.clamp(y,4,Math.max(4,height-h-5));
      let y=clampY(i?py+7:py-h-7);
      if(previous&&x<previous.right+3&&x+w>previous.left-3&&y<previous.bottom+3&&y+h>previous.top-3){
        y=previous.bottom+4+h<height?previous.bottom+4:clampY(previous.top-h-4);
      }
      el.style.left=x+"px";el.style.top=y+"px";
      previous={left:x,right:x+w,top:y,bottom:y+h};
    });
  }
  let requested=0;
  function invalidate(){if(!requested)requested=requestAnimationFrame(()=>{
    requested=0;renderer.render(scene,camera);markersToScreen();
  });}
  function fit(){
    const bounds=new T.Box3();
    for(const d of Object.values(parts))bounds.expandByObject(d.mesh);
    bounds.expandByObject(cables);
    const center=bounds.getCenter(new T.Vector3());
    const back=new T.Vector3(.24,1.02,1.02).normalize(),right=new T.Vector3(0,1,0).cross(back).normalize(),
          up=back.clone().cross(right), t=Math.tan(camera.fov*Math.PI/360);
    let dist=22;
    for(const x of [bounds.min.x,bounds.max.x])for(const y of [bounds.min.y,bounds.max.y])for(const z of [bounds.min.z,bounds.max.z]){
      const offset=new T.Vector3(x,y,z).sub(center);
      dist=Math.max(dist,offset.dot(back)+1.08*Math.max(Math.abs(offset.dot(up))/t,Math.abs(offset.dot(right))/(t*camera.aspect)));
    }
    controls.target.copy(center);camera.position.copy(center).addScaledVector(back,dist);
    controls.maxDistance=Math.max(650,dist*3);camera.far=Math.max(2500,dist*5);
    camera.updateProjectionMatrix();controls.update();invalidate();
  }
  let viewportWidth=0, viewportHeight=0;
  function resize() {
    const w=frame.clientWidth,h=frame.clientHeight;
    if(w<2 || h<2 || (w===viewportWidth && h===viewportHeight))return;
    viewportWidth=w;viewportHeight=h;
    renderer.setSize(w,h,false);camera.aspect=w/h;camera.updateProjectionMatrix();fit();
  }
  controls.addEventListener("change",invalidate);
  const observer=new ResizeObserver(resize);observer.observe(frame);
  const ray=new T.Raycaster(), mouse=new T.Vector2(), up=new T.Vector3(0,1,0);
  function cast(evt){
    const rect=canvas.getBoundingClientRect();
    mouse.set((evt.clientX-rect.left)/rect.width*2-1,1-(evt.clientY-rect.top)/rect.height*2);
    ray.setFromCamera(mouse,camera);
  }
  function hit(evt) {
    cast(evt);
    if(grip.visible){
      const handle=ray.intersectObjects(grip.children.filter(o=>o.visible),false)[0];
      if(handle)return {mode:handle.object.userData.mode};
    }
    const objects=[...cables.children.filter(m=>m.visible),...Object.values(parts).filter(d=>!d.parent&&d.mesh.visible).map(d=>d.mesh)];
    for(const item of ray.intersectObjects(objects,true)){
      for(let o=item.object;o;o=o.parent){
        if(o.userData.wire)return {wire:o.userData.wire};
        if(o.userData.part)return {part:o.userData.part};
      }
    }
    const rect=canvas.getBoundingClientRect(),x=evt.clientX-rect.left,y=evt.clientY-rect.top;
    let closestWire="",best=evt.pointerType==="touch"?10:6;
    for(const mesh of cables.children){
      const points=mesh.userData.path;if(!mesh.visible||!points)continue;
      let last=null;
      for(const point of points){
        const p=point.clone().project(camera),cx=(p.x+1)*rect.width/2,cy=(1-p.y)*rect.height/2;
        if(last&&p.z>=-1&&p.z<=1){
          const dx=cx-last.x,dy=cy-last.y,t=T.MathUtils.clamp(((x-last.x)*dx+(y-last.y)*dy)/(dx*dx+dy*dy||1),0,1);
          const dist=Math.hypot(x-last.x-t*dx,y-last.y-t*dy);
          if(dist<best){best=dist;closestWire=mesh.userData.wire;}
        }
        last={x:cx,y:cy};
      }
    }
    return closestWire?{wire:closestWire}:{};
  }
  let drag=null, press=null;
  const plane=new T.Plane(up,0);
  function pointOnTable(evt,y){
    cast(evt);plane.constant=-y;return ray.ray.intersectPlane(plane,new T.Vector3());
  }
  canvas.addEventListener("pointerdown",event=>{
    if(!event.isPrimary||event.button!==0){press=null;return;}
    const target=hit(event);press={x:event.clientX,y:event.clientY,target};
    const id=target.mode?selectedPart:target.part,d=parts[id];
    const mode=target.mode || (d&&!d.parent&&!d.fixed?"move":null);
    if(!mode||!d)return;
    const start=pointOnTable(event,d.mesh.position.y);if(!start)return;
    ui.part(id);
    drag={id:event.pointerId,d,mode,start,pos:d.mesh.position.clone(),angle:d.mesh.rotation.y};
    controls.enabled=false;canvas.setPointerCapture(event.pointerId);event.stopImmediatePropagation();
  },true);
  canvas.addEventListener("pointermove",event=>{
    if(!drag||event.pointerId!==drag.id)return;
    const {d,start,pos}=drag,p=pointOnTable(event,pos.y);if(!p)return;
    const old=d.mesh.position.clone(),angle=d.mesh.rotation.y;
    if(drag.mode==="turn"){
      d.mesh.rotation.y=drag.angle+Math.atan2(p.x-pos.x,p.z-pos.z)-Math.atan2(start.x-pos.x,start.z-pos.z);
    } else {
      const goal=pos.clone().add(p.sub(start));goal.y=pos.y;
      if(drag.mode==="x")goal.z=pos.z;
      if(drag.mode==="z")goal.x=pos.x;
      if(d.mount){
        const {x,z}=d.firstPeg,hole=closest(boards.get(d.mount.board).holes,goal.x+x,goal.z+z);
        goal.x=hole.x-x;goal.z=hole.z-z;
      }
      d.mesh.position.copy(goal);
    }
    if(d.mesh.position.equals(old) && d.mesh.rotation.y===angle){event.stopImmediatePropagation();return;}
    try{applyPlan(planConnections());setGrip();}
    catch {d.mesh.position.copy(old);d.mesh.rotation.y=angle;scene.updateMatrixWorld(true);}
    event.stopImmediatePropagation();
  },true);
  function finish(event){
    if(drag && drag.id===event.pointerId){
      drag=null;controls.enabled=true;press=null;event.stopImmediatePropagation();return;
    }
    if(event.type==="pointerup"&&press&&Math.hypot(event.clientX-press.x,event.clientY-press.y)<5){
      if(press.target.part)ui.part(press.target.part);
      else if(press.target.wire)ui.wire(press.target.wire);
      else if(!press.target.part&&!press.target.mode)ui.clear();
    }
    press=null;
  }
  for(const type of ["pointerup","pointercancel","lostpointercapture"])canvas.addEventListener(type,finish,true);
  function selection(part,wire,shown=null) {
    visibleWires=shown?.wires??null;
    // Board-mounted components inherit their host's visibility.
    for(const [id,d] of Object.entries(parts)){
      if(!d.parent)d.mesh.visible=!shown||shown.parts.has(id);
    }
    selectedPart=part;selectedWire=wire;setGrip();paintSelection();
  }
  function reset(){
    for(const d of Object.values(parts)){d.mesh.position.copy(d.initial);d.mesh.rotation.y=d.initialAngle;}
    wiring=null;setGrip();applyPlan(planConnections());fit();
  }
  applyPlan(planConnections());resize();
  return {selection,reset,resize,
    wireColor(id,focused){const p=paint.get(id);return focused?p?.focusColor:p?.restColor;}};
}
