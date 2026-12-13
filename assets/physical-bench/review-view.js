// Capture the same part factory used by the delivered page, with other components and wires removed.
function captureBenchPart({project,id,view}) {
  const T=BenchThree, scene=new T.Scene();
  let root;
  if(project.view==="experiment"){
    const parts=makeAssembly(BenchParts,project).parts;
    root=parts[id]?.mesh;
    for(const child of Object.values(parts))if(child.parent===id && child.mesh.parent!==root){
      root.add(child.mesh);child.mesh.position.fromArray(child.at || [0,0,0]);
    }
  }else{
    const model=makeModel(BenchParts,project);
    root=project.parts.filter(p=>!p.onboard).length===1 ? model : model.getObjectByName(id);
  }
  if(!root?.isObject3D)throw Error(id+" 缺少可单独观察的实体模型组");
  scene.attach(root);scene.updateMatrixWorld(true);
  const box=new T.Box3().setFromObject(root),mid=box.getCenter(new T.Vector3());
  const span=box.getSize(new T.Vector3()).length();
  if(!span || !Number.isFinite(span))throw Error(id+" 的模型没有有效外形");
  scene.background=new T.Color(0xefeee7);
  scene.add(new T.HemisphereLight(0xfffcf6,0xc4c4c0,2.2));
  const lamp=new T.DirectionalLight(0xfff4e0,2);
  const [az,el,roll]=(view.camera || [0,90,0]).map(x=>x*Math.PI/180);
  const direction=new T.Vector3(Math.sin(az)*Math.cos(el),Math.sin(el),Math.cos(az)*Math.cos(el));
  lamp.position.copy(mid).addScaledVector(direction,span).add(new T.Vector3(-span*.4,span*.2,span*.2));
  lamp.target.position.copy(mid);scene.add(lamp,lamp.target);
  // The compact Three.js kit exposes its orthographic camera through DirectionalLight.
  const cam=lamp.shadow.camera.clone();
  cam.position.copy(mid).addScaledVector(direction,span*3);
  cam.up.set(-Math.sin(az)*Math.sin(el),Math.cos(el),-Math.cos(az)*Math.sin(el));
  cam.lookAt(mid);cam.rotateZ(roll);cam.updateMatrixWorld(true);
  function visible(object){
    for(let p=object;p;p=p.parent)if(!p.visible)return false;
    return true;
  }
  function projected(object){
    const result=new T.Box3(), matrix=new T.Matrix4();
    object.traverseVisible(m=>{
      if(!m.isMesh || m.userData.benchText)return;
      const geometry=m.isInstancedMesh?m:m.geometry;
      if(!geometry.boundingBox)geometry.computeBoundingBox();
      matrix.multiplyMatrices(cam.matrixWorldInverse,m.matrixWorld);
      result.union(geometry.boundingBox.clone().applyMatrix4(matrix));
    });
    return result;
  }
  const outline=projected(root),ext=outline.getSize(new T.Vector3());
  if(!(ext.x>0 && ext.y>0))throw Error(id+" 缺少可见的立体几何");
  Object.assign(cam,{left:outline.min.x,right:outline.max.x,top:outline.max.y,bottom:outline.min.y,
                     near:span*.05,far:span*8});
  cam.updateProjectionMatrix();
  const canvas=document.createElement("canvas"), render=new T.WebGLRenderer({canvas,antialias:true,preserveDrawingBuffer:true});
  const scale=540/Math.max(ext.x,ext.y);
  render.setSize(Math.max(1,Math.round(ext.x*scale)),Math.max(1,Math.round(ext.y*scale)),false);
  render.render(scene,cam);
  const ray=new T.Raycaster(),marks=[],errors=[],texts=[];
  root.traverseVisible(o=>{if(o.userData.benchText)texts.push(o);});
  const belonging=(o,parent)=>{for(let p=o;p;p=p.parent)if(p===parent)return true;return false;};
  function at(x,y){
    ray.setFromCamera(new T.Vector2(2*(x-outline.min.x)/ext.x-1,2*(y-outline.min.y)/ext.y-1),cam);
    return ray.intersectObject(root,true).filter(h=>h.object.isMesh && visible(h.object));
  }
  for(const mark of view.landmarks){
    const matches=[];
    root.traverseVisible(o=>{if(o.name===mark.mesh)matches.push(o);});
    const target=matches[0], bounds=target && projected(target);
    if(matches.length!==1 || bounds.isEmpty()){
      errors.push(id+" 缺少唯一的可见实体 "+mark.mesh);marks.push(null);continue;
    }
    const c=bounds.getCenter(new T.Vector3()), size=bounds.getSize(new T.Vector3());
    const xy=[(c.x-outline.min.x)/ext.x,(outline.max.y-c.y)/ext.y];
    marks.push(xy);
    if(xy.some((v,i)=>Math.abs(v-mark.xy[i])>.12))
      errors.push(id+" 的 "+mark.mesh+" 与照片位置不符 ("+xy.map(v=>v.toFixed(2)).join(", ")+")");
    const samples=[0,-.25,.25,-.43,.43];
    if(!samples.some(dx=>samples.some(dy=>{
      const hit=at(c.x+dx*size.x,c.y+dy*size.y).find(h=>!h.object.userData.benchText);
      return hit && belonging(hit.object,target);
    })))errors.push(id+" 的 "+mark.mesh+" 在所选视角不可见");
    if(mark.plain)for(const label of texts){
      const pos=label.getWorldPosition(new T.Vector3()).applyMatrix4(cam.matrixWorldInverse);
      if(pos.x<bounds.min.x || pos.x>bounds.max.x || pos.y<bounds.min.y || pos.y>bounds.max.y)continue;
      const hits=at(pos.x,pos.y),front=hits[0],body=hits.find(h=>belonging(h.object,target));
      if(front?.object===label && body && front.distance<=body.distance+.02)
        errors.push(id+" 的素面 "+mark.mesh+" 上多出标记 "+label.userData.benchText);
    }
  }
  const image=canvas.toDataURL("image/png");
  render.dispose();render.forceContextLoss();
  return {image,marks,errors};
}
