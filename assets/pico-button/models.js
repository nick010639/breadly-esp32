// Original non-wireless Raspberry Pi Pico, in mm. Pin 1 is by the micro-USB end.
function makeAssembly({T,box,cylinder,plate,label,material}, experiment) {
  const green=0x246445, black=material(0x232628), tin=material(0xc3c7c4,.55,.32);
  const gold=material(0xc4a257,.48,.37), grey=material(0x616d69), light=material(0xd9d2ba);
  const pico=new T.Group(), leads=[], drill=[], near=8.89, far=-8.89;
  const col=i=>(i-9.5)*2.54;
  for (const z of [far,near]) for(let i=0;i<20;i++){
    leads.push([col(i),z]);drill.push([col(i),z,.46]);
  }
  for(const x of [-23.5,23.5])for(const z of [-5.7,5.7])drill.push([x,z,1.05]);
  const pcb=plate(pico,51,21,2.8,1,green,1.15,drill);
  for(const z of [far,near]){
    box(pico,0,1.35,z,50.5,2.6,2.35,black,.12);
    for(let i=0;i<20;i++){
      box(pico,col(i),1.0,z,.57,5.9,.57,gold);
      cylinder(pico,col(i),3.84,z,.72,.10,tin);
    }
  }
  // USB housing and tongue, user button, QFN package, flash and discrete components.
  box(pico,-24.1,5.05,0,6.0,2.5,7.6,tin,.48);box(pico,-27.14,5.05,0,.12,1.55,5.95,black,.07);
  box(pico,-27.23,4.92,0,.10,.36,4.8,light);
  const soc=box(pico,-.9,4.28,.2,7.1,.92,7.1,black,.18);soc.rotation.y=Math.PI/4;
  label(pico,"RP2040",-.9,4.77,.2,5.8,1.15);
  box(pico,-13.3,4.36,3.0,3.4,1.05,3.8,tin,.12);
  box(pico,-13.3,5.03,3.0,2.15,.55,2.55,light,.12);
  label(pico,"BOOTSEL",-13.3,3.87,6.05,6,.85);
  box(pico,8.2,4.2,-2.0,4.7,.78,3.9,black,.10);
  for(const x of [6.6,7.65,8.75,9.8])for(const z of [-4.18,.18])box(pico,x,3.99,z,.45,.29,.81,tin);
  for(const [x,z] of [[-17,-2.9],[-15,-2.5],[-11,-1.8],[-8,1.2],[-7,3],[6,4.1],[12,-3.7],[13.8,-3.7],[15,2.7]]){
    box(pico,x,4.02,z,1.55,.42,.82,light,.06);
    for(const dx of [-.65,.65])box(pico,x+dx,4.03,z,.27,.45,.84,tin);
  }
  box(pico,-11.9,4.17,-3.8,3.0,.65,2.1,tin,.15);
  label(pico,"Raspberry Pi",14.1,3.87,.8,8.6,1.05);
  label(pico,"Pico",14.1,3.87,3.25,6.7,2.0);
  const names=["0","1","G","2","3","4","5","G","6","7","8","9","G","10","11","12","13","G","14","15"];
  for(let i=0;i<20;i++) label(pico,names[i],col(i),3.87,7.3,1.65,.82);
  const led=new T.Group();box(led,0,.18,0,1.8,.32,.92,tin,.07);
  box(led,0,.42,0,1.1,.46,.8,material(0x9bb882),.09);
  const key=new T.Group(),buttonPegs=[[-2.54,0],[2.54,0]];
  for(const [x,z] of buttonPegs)box(key,x,-.25,z,.52,3.3,.54,tin);
  const housing=new T.Group();key.add(housing);
  box(housing,0,1.25,0,6,2.50,6,black,.35);
  box(housing,0,2.63,0,5.82,.42,5.82,tin,.28);
  for(const x of [-2.12,2.12])for(const z of [-2.12,2.12])cylinder(housing,x,2.95,z,.43,.33,grey);
  cylinder(housing,0,3.04,0,2.07,.79,black);cylinder(housing,0,5.15,0,1.74,3.70,black);

  return {
    parts:{
      pico:{mesh:pico,body:pcb,size:[51,21],mount:{board:"BB1",at:"C3",pegs:leads},
        pins:{"VSYS":[col(1),3.86,far],"GP15":[col(19),3.86,near],"GND":[col(17),3.86,near]},
        note:"原版 Pico 轮廓、排针及所用端子按官方尺寸图和引脚图建立。芯片、丝印和连接器外观为教学近似，示意已焊下插排针。"},
      key:{mesh:key,body:housing,size:[6,6],mount:{board:"BB1",at:"H25",pegs:buttonPegs},
        pins:{"触点 A":[-2.54,.1,0],"触点 B":[2.54,.1,0]},
        note:"两脚常开按钮，按本型号 6 × 6 × 7 mm、5.08 mm 脚距建模。"},
      led:{mesh:led,parent:"pico",at:[-18.3,3.84,4.5],pins:{},
        note:"板载指示灯，装在 Pico 上，随开发板一起移动。"}
    },
    routes:{
      "key-signal":{color:"#bc9348",rise:5.6,fromRow:"I",toRow:"I"}
    }
  };
}
