// Helpers for authoring the project-specific makeAssembly(kit, experiment) function.
// Units are millimetres. X and Z lie on the tabletop, Y points upward.
const BenchParts = (() => {
  const T = BenchThree, materials = new Map();
  function material(color, metalness=0, roughness=.52) {
    const key = [color,metalness,roughness].join("/");
    if (!materials.has(key)) materials.set(key,new T.MeshStandardMaterial({color,metalness,roughness}));
    return materials.get(key);
  }
  function add(root, shape, paint, x, y, z) {
    const mesh=new T.Mesh(shape,paint); mesh.position.set(x,y,z);
    mesh.castShadow=mesh.receiveShadow=true; root.add(mesh); return mesh;
  }
  function box(root,x,y,z,w,h,d,paint,r=0) {
    const shape=r?new T.RoundedBoxGeometry(w,h,d,2,r):new T.BoxGeometry(w,h,d);
    return add(root,shape,paint,x,y,z);
  }
  function cylinder(root,x,y,z,r,h,paint) {
    return add(root,new T.CylinderGeometry(r,r,h,28),paint,x,y,z);
  }
  function label(root,text,x,y,z,width,depth,color="#f4f2dd",angle=0,fitText=false) {
    const cv=document.createElement("canvas"); cv.width=512; cv.height=96;
    const ctx=cv.getContext("2d"); ctx.font="bold 64px Arial,sans-serif";
    if(fitText){
      cv.width=Math.ceil(ctx.measureText(text).width)+16;
      ctx.font="bold 64px Arial,sans-serif";
    }
    ctx.fillStyle=color; ctx.textAlign="center"; ctx.textBaseline="middle";
    ctx.fillText(text,cv.width/2,50,cv.width-12);
    const map=new T.CanvasTexture(cv); map.colorSpace=T.SRGBColorSpace;
    const mesh=add(root,new T.PlaneGeometry(width,depth),
      new T.MeshBasicMaterial({map,transparent:true,depthWrite:false,toneMapped:false}),x,y,z);
    mesh.rotation.order="YXZ"; mesh.rotation.set(-Math.PI/2,angle,0,"YXZ");
    mesh.userData.benchText=text;
    mesh.castShadow=mesh.receiveShadow=false; return mesh;
  }
  function plate(root,w,d,bottom,thickness,color,radius=1.2,drills=[]) {
    const x=w/2,z=d/2,r=Math.min(radius,x,z), shape=new T.Shape();
    shape.moveTo(-x+r,-z);shape.lineTo(x-r,-z);shape.quadraticCurveTo(x,-z,x,-z+r);
    shape.lineTo(x,z-r);shape.quadraticCurveTo(x,z,x-r,z);shape.lineTo(-x+r,z);
    shape.quadraticCurveTo(-x,z,-x,z-r);shape.lineTo(-x,-z+r);shape.quadraticCurveTo(-x,-z,-x+r,-z);
    for (const [px,pz,holeRadius] of drills) {
      const hole=new T.Path();hole.absarc(px,-pz,holeRadius,0,Math.PI*2,true);shape.holes.push(hole);
    }
    const geo=new T.ExtrudeGeometry(shape,{depth:thickness,bevelEnabled:false,curveSegments:9});
    geo.rotateX(-Math.PI/2);return add(root,geo,material(color),0,bottom,0);
  }
  function checkBodyDimensions(body, part) {
    if (!body?.isObject3D) throw Error(part.id + " is missing its physical body mesh");
    const size = new T.Box3().setFromObject(body).getSize(new T.Vector3());
    const nominal = part.modelEvidence?.sizeMm;
    if (!nominal || ![size.x, size.z, size.y].every((n, i) => Math.abs(n - nominal[i]) < .05)) {
      throw Error(part.id + " 3D body differs from its documented dimensions");
    }
  }
  return {T,material,box,cylinder,label,plate,checkBodyDimensions};
})();
