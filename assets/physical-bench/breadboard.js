// Geometry in millimetres. The socket map and mould use the same dimensions.
function makeBreadboard(spec) {
const T = BenchThree;
const {RoundedBoxGeometry} = T;
const pitch = 2.54, [unitWidth, unitDepth, deck] = spec.sizeMm;
const letters = "ABCDEFGHIJ", count = spec.columns, fieldOffset = spec.fieldOffset || 0;
const rowPitch = [-5.5,-4.5,-3.5,-2.5,-1.5,1.5,2.5,3.5,4.5,5.5];
const columnX = column => (column - (count+1)/2) * pitch;
const rowZ = row => fieldOffset + rowPitch[letters.indexOf(row)] * pitch;
const railCols = [];
for(const first of spec.railStartX){
  for(let i=0;i<5;i++)railCols.push(first+i*pitch);
}
const railZ = spec.railZ;
const railRows = ["A+","A-","J+","J-"].map((name,i)=>[name,railZ[i]]);
const material=(color,roughness=.6,metalness=0)=>new T.MeshStandardMaterial({color,roughness,metalness});
function part(root,geometry,mat,x=0,y=0,z=0){
  const mesh=new T.Mesh(geometry,mat);mesh.position.set(x,y,z);
  mesh.castShadow=true;mesh.receiveShadow=true;root.add(mesh);return mesh;
}
function body(root,w,h,d,r,mat,y,z=0){
  return part(root,new RoundedBoxGeometry(w,h,d,2,r),mat,0,y,z);
}

// The top is an actual perforated sheet. Each square well has a bevel,
// opaque inner walls and a recessed pair of spring contacts.
function perforations(root,rows,cols){
  const top=[],bevel=[],walls=[],clips=[];
  function quad(out,a,b,c,d){out.push(...a,...b,...c,...a,...c,...d)}
  const ring=(x,y,z,r)=>[[x-r,y,z-r],[x-r,y,z+r],[x+r,y,z+r],[x+r,y,z-r]];
  for(const z of rows)for(const x of cols){
    const outer=ring(x,deck,z,pitch/2), mouth=ring(x,deck,z,.81);
    const lip=ring(x,deck-.33,z,.59), bottom=ring(x,deck-1.12,z,.56);
    for(let i=0;i<4;i++){
      const j=(i+1)%4;
      quad(top,outer[i],outer[j],mouth[j],mouth[i]);
      quad(bevel,mouth[i],mouth[j],lip[j],lip[i]);
      quad(walls,lip[i],lip[j],bottom[j],bottom[i]);
    }
    for(const side of [-1,1]){
      const a=x+side*.51,b=x+side*.27;
      quad(clips,[a,deck-.77,z-.40],[a,deck-.77,z+.40],[b,deck-1.01,z+.36],[b,deck-1.01,z-.36]);
    }
    quad(walls,bottom[0],bottom[1],bottom[2],bottom[3]);
  }
  for(const [data,mat] of [[top,materials.face],[bevel,materials.bevel],[walls,materials.well],[clips,materials.contact]]){
    const geo=new T.BufferGeometry();geo.setAttribute("position",new T.Float32BufferAttribute(data,3));geo.computeVertexNormals();
    const sheet=part(root,geo,mat);sheet.castShadow=false;
  }
}
const materials={
  face:material(0xe8e4d7), bevel:material(0xc9c5b7), well:material(0x57564f),
  contact:material(0xab9b7d,.43,.48),body:material(0xdbd7c9),base:material(0xbab8ac),
  boot:material(0x252626,.60),pin:material(0xc99f55,.32,.56)
};
materials.contact.side=T.DoubleSide;
function printing(root){
  const canvas=document.createElement("canvas");canvas.width=Math.ceil(unitWidth*20);canvas.height=1100;
  const ctx=canvas.getContext("2d");ctx.scale(canvas.width/unitWidth,canvas.height/unitDepth);ctx.translate(unitWidth/2,unitDepth/2);
  ctx.textAlign="center";ctx.textBaseline="middle";ctx.fillStyle="#50504a";
  ctx.font="bold 1.38px Consolas, monospace";
  for(let col=1;col<=count;col++)if(col===1||col%5===0){
    for(const z of [rowZ("A")-2.1,rowZ("J")+2.10])ctx.fillText(String(col),columnX(col),z);
  }
  for(const row of letters)for(const side of [-1,1])ctx.fillText(row,side*(unitWidth/2-1.8),rowZ(row));
  for(const [index,[rail,row]] of railRows.entries()){
    if(spec.removedRails?.includes(rail))continue;
    const positive=rail.endsWith("+"),z=row+Math.sign(row-railZ[index^1])*1.95;
    ctx.strokeStyle=ctx.fillStyle=positive?"#be4c42":"#427faf";ctx.lineWidth=.29;
    const sections=spec.continuousRailMarkings?[spec.railStartX.length]:spec.railSections;
    let offset=0;
    for(const length of sections){
      ctx.beginPath();ctx.moveTo(railCols[offset]-1,z);offset+=5*length;
      ctx.lineTo(railCols[offset-1]+1,z);ctx.stroke();
    }
    ctx.font="bold 2px Arial";
    for(const x of [-1,1])ctx.fillText(positive?"+":"−",x*(unitWidth/2-2),z);
  }
  const tex=new T.CanvasTexture(canvas);tex.colorSpace=T.SRGBColorSpace;tex.anisotropy=8;
  const m=part(root,new T.PlaneGeometry(unitWidth,unitDepth),new T.MeshBasicMaterial({map:tex,transparent:true,depthWrite:false,toneMapped:false}),0,deck+.023);
  m.rotation.x=-Math.PI/2;m.castShadow=false;m.receiveShadow=false;
}
function makeUnit(){
  const root=new T.Group();
  // A decimal mould edge can fall between two GPU floats. Choose the enclosing
  // coordinate so adjacent skins still meet at their exact layout boundary.
  function outerEdge(half){
    const f=Math.fround(half);
    return f<half?f+2**(Math.floor(Math.log2(f))-23):f;
  }
  const halfWidth=outerEdge(unitWidth/2),halfDepth=outerEdge(unitDepth/2);
  body(root,unitWidth,1.12,unitDepth,.55,materials.base,.6);
  body(root,unitWidth,deck-1.15,unitDepth,.68,materials.body,(deck-1.15)/2+.02);
  const allCols=Array.from({length:count},(_,i)=>columnX(i+1));
  const template=new T.BoxGeometry(1,1,1), corners=template.getAttribute("position");
  const vertices=[],indices=[];
  function strip(x0,x1,z0,z1,h=.18,y=deck){
    if(x1<=x0||z1<=z0)return;
    // Store the actual mould edges. Reconstructing them from float32 box centres and
    // half-widths can round two adjacent faces away from their common boundary.
    const first=vertices.length/3;
    for(let i=0;i<corners.count;i++){
      vertices.push(corners.getX(i)<0?x0:x1,corners.getY(i)<0?y-h:y,corners.getZ(i)<0?z0:z1);
    }
    for(const index of template.index.array)indices.push(first+index);
  }
  function band(rows,cols,z0,z1){
    perforations(root,rows,cols);
    const x0=-halfWidth,x1=halfWidth,d=pitch/2;
    strip(x0,x1,z0,rows[0]-d);strip(x0,x1,rows.at(-1)+d,z1);
    let left=x0;
    for(const x of cols){if(x-d-left>.001)strip(left,x-d,rows[0]-d,rows.at(-1)+d);left=x+d}
    strip(left,x1,rows[0]-d,rows.at(-1)+d);
  }
  const nearEdge=spec.removedRails?.includes("A+")?-halfDepth:fieldOffset-17.80;
  const farEdge=spec.removedRails?.includes("J+")?halfDepth:fieldOffset+17.80;
  band([...letters.slice(0,5)].map(rowZ),allCols,nearEdge,fieldOffset-1.85);
  band([...letters.slice(5)].map(rowZ),allCols,fieldOffset+1.85,farEdge);
  for(const [i,pair] of [railZ.slice(0,2),railZ.slice(2)].entries()){
    if(spec.removedRails?.includes(i===0?"A+":"J+"))continue;
    const rows=pair.sort((a,b)=>a-b);
    band(rows,railCols,i===0?-halfDepth:farEdge,i===0?nearEdge:halfDepth);
  }
  strip(-halfWidth,halfWidth,fieldOffset-1.85,fieldOffset+1.85,.22,deck-.90);
  for(const s of [-1,1]){
    const z=fieldOffset+s*1.76;
    strip(-halfWidth,halfWidth,z-.10,z+.10,.89,deck-.03);
  }
  template.dispose();
  const panels=new T.BufferGeometry();
  panels.setAttribute("position",new T.Float32BufferAttribute(vertices,3));
  panels.setIndex(indices);panels.computeVertexNormals();
  part(root,panels,materials.face).castShadow=false;
  printing(root);
  return root;
}
const holes = [];
for (const row of letters) for (let column = 1; column <= count; column++) {
  holes.push({row, column, x:columnX(column), z:rowZ(row), address:row+column,
              bank:letters.indexOf(row)<5 ? 0:1});
}
const rails=new Map();
for(const [name,z] of railRows){
  if(spec.removedRails?.includes(name))continue;
  let offset=0;
  for(const [i,groups] of spec.railSections.entries()){
    const rail=spec.railSections.length===1?name:name+"·"+(i+1);
    const cols=railCols.slice(offset,offset+groups*5);
    rails.set(rail,cols.map((x,j)=>({x,z,address:rail+"#"+(j+1)})));
    offset+=groups*5;
  }
}
return {mesh:makeUnit(), deck, holes, rails};
}
