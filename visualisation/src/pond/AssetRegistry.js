import * as THREE from 'three';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';

const mat=(color,roughness=.9,options={})=>new THREE.MeshStandardMaterial({color,roughness,...options});
const mesh=(geometry,material)=>{const value=new THREE.Mesh(geometry,material);value.castShadow=true;value.receiveShadow=true;return value};

function island(){
  const outer=new THREE.Shape();
  for(let i=0;i<40;i++){const a=i/40*Math.PI*2,r=3.05*(1+.055*Math.sin(i*2.31)+.035*Math.cos(i*4.17)),x=Math.cos(a)*r,z=Math.sin(a)*r*.78;i?outer.lineTo(x,z):outer.moveTo(x,z)}
  const hole=new THREE.Path();
  for(let i=39;i>=0;i--){const a=i/40*Math.PI*2,r=1.88*(1+.035*Math.sin(i*2.7)),x=Math.cos(a)*r,z=Math.sin(a)*r*.72;i===39?hole.moveTo(x,z):hole.lineTo(x,z)}
  outer.holes.push(hole); const geo=new THREE.ExtrudeGeometry(outer,{depth:.44,bevelEnabled:true,bevelSize:.12,bevelThickness:.1,bevelSegments:2});geo.rotateX(Math.PI/2);geo.translate(0,-.08,0);
  return mesh(geo,mat(0x676158,1));
}
function rock(variant=0){const g=new THREE.DodecahedronGeometry(variant?.34:.27,0);g.scale(1.25,.72,.9);return mesh(g,mat(variant?0x77736d:0x868077,1))}
function moss(variant=0){const g=new THREE.Group();for(let i=0;i<4+(variant||0);i++){const m=mesh(new THREE.IcosahedronGeometry(.16+.04*(i%2),1),mat(variant?0x66815d:0x789069,1));m.position.set((i-1.5)*.12,.05*Math.sin(i),.08*Math.cos(i));m.scale.y=.55;g.add(m)}return g}
function flower(variant=0){const g=new THREE.Group(),stem=mesh(new THREE.CylinderGeometry(.018,.024,.34,5),mat(0x647b58));stem.position.y=.17;g.add(stem);for(let i=0;i<5;i++){const p=mesh(new THREE.SphereGeometry(.075,6,4),mat(variant?0xe9a28e:0xe8d59c));const a=i/5*Math.PI*2;p.position.set(Math.cos(a)*.07,.38,Math.sin(a)*.07);p.scale.set(1,.35,.65);g.add(p)}return g}
function sprout(){const g=new THREE.Group();for(const s of [-1,1]){const stem=mesh(new THREE.CylinderGeometry(.015,.022,.36,5),mat(0x5c7654));stem.rotation.z=s*.25;stem.position.set(s*.04,.18,0);g.add(stem);const leaf=mesh(new THREE.SphereGeometry(.1,7,4),mat(0x7d986d));leaf.scale.set(1,.28,.58);leaf.position.set(s*.12,.37,0);leaf.rotation.z=s*.4;g.add(leaf)}return g}
function grass(){const g=new THREE.Group();for(let i=0;i<6;i++){const blade=mesh(new THREE.ConeGeometry(.035,.42,4),mat(0x718b62));blade.position.set((i-2.5)*.045,.21,.04*Math.sin(i));blade.rotation.z=(i-2.5)*.045;g.add(blade)}return g}
function lily(){const shape=new THREE.Shape();shape.absarc(0,0,.22,0,Math.PI*1.82);shape.lineTo(0,0);const g=new THREE.ShapeGeometry(shape,16);g.rotateX(-Math.PI/2);return mesh(g,mat(0x789866,.85,{side:THREE.DoubleSide}))}
function cloud(variant=0){const g=new THREE.Group();for(let i=0;i<(variant?4:3);i++){const m=mesh(new THREE.IcosahedronGeometry(.35-i*.035,2),mat(0xffffff,1,{transparent:true,opacity:.92}));m.position.set((i-1.2)*.35,.08*Math.sin(i),.05*Math.cos(i));m.scale.y=.62;g.add(m)}return g}

export const ASSET_REGISTRY={
  island:{id:'island',path:'/models/terrain/island.glb',scale:[1,1,1],origin:'surface centre; Y up; island top at Y=0',rotation:[0,0,0],region:'terrain',fallback:island},
  rock_01:{id:'rock_01',path:'/models/rocks/rock_01.glb',scale:[1,1,1],origin:'bottom centre',rotation:[0,0,0],region:'shore',fallback:()=>rock(0)},
  rock_02:{id:'rock_02',path:'/models/rocks/rock_02.glb',scale:[1,1,1],origin:'bottom centre',rotation:[0,0,0],region:'shore',fallback:()=>rock(1)},
  moss_01:{id:'moss_01',path:'/models/vegetation/moss_01.glb',scale:[1,1,1],origin:'ground contact centre',rotation:[0,0,0],region:'shore',fallback:()=>moss(0)},
  moss_02:{id:'moss_02',path:'/models/vegetation/moss_02.glb',scale:[1,1,1],origin:'ground contact centre',rotation:[0,0,0],region:'shore',fallback:()=>moss(1)},
  flower_01:{id:'flower_01',path:'/models/vegetation/flower_01.glb',scale:[1,1,1],origin:'stem base',rotation:[0,0,0],region:'vegetation',fallback:()=>flower(0)},
  flower_02:{id:'flower_02',path:'/models/vegetation/flower_02.glb',scale:[1,1,1],origin:'stem base',rotation:[0,0,0],region:'vegetation',fallback:()=>flower(1)},
  sprout_01:{id:'sprout_01',path:'/models/vegetation/sprout_01.glb',scale:[1,1,1],origin:'root/base centre',rotation:[0,0,0],region:'vegetation',fallback:sprout},
  grass_01:{id:'grass_01',path:'/models/vegetation/grass_01.glb',scale:[1,1,1],origin:'root/base centre',rotation:[0,0,0],region:'vegetation',fallback:grass},
  lily_pad:{id:'lily_pad',path:'/models/vegetation/lily_pad.glb',scale:[1,1,1],origin:'pad centre on water plane',rotation:[0,0,0],region:'water',fallback:lily},
  cloud_01:{id:'cloud_01',path:'/models/atmosphere/cloud_01.glb',scale:[1,1,1],origin:'volume centre',rotation:[0,0,0],region:'atmosphere',fallback:()=>cloud(0)},
  cloud_02:{id:'cloud_02',path:'/models/atmosphere/cloud_02.glb',scale:[1,1,1],origin:'volume centre',rotation:[0,0,0],region:'atmosphere',fallback:()=>cloud(1)},
};

export class AssetLoader{
  constructor(){this.loader=new GLTFLoader()}
  instantiate(assetId,mode='auto'){
    const spec=ASSET_REGISTRY[assetId];if(!spec)throw new Error(`Unknown asset: ${assetId}`);
    const wrapper=new THREE.Group();wrapper.userData={assetId,source:'greybox'};
    const useFallback=()=>{wrapper.clear();wrapper.add(spec.fallback());wrapper.userData.source='greybox'};
    useFallback();
    wrapper.userData.ready=mode==='greybox'?Promise.resolve(wrapper):this.loader.loadAsync(spec.path).then(gltf=>{wrapper.clear();wrapper.add(gltf.scene);wrapper.userData.source='glb';return wrapper}).catch(error=>{wrapper.userData.loadError=String(error?.message||error);return wrapper});
    return wrapper;
  }
}
