import * as THREE from 'three';

export class PlantRenderer{
  constructor(canvas,device=false){
    this.canvas=canvas; this.device=device; this.scene=new THREE.Scene(); this.scene.background=new THREE.Color(0x07120f);
    this.camera=new THREE.PerspectiveCamera(device?34:36,1,.1,100); this.camera.position.set(device?3.7:5.5,device?2.6:3.5,device?5.2:7); this.camera.lookAt(0,device?1.35:1.8,0);
    this.renderer=new THREE.WebGLRenderer({canvas,antialias:true,preserveDrawingBuffer:true,alpha:false}); this.renderer.setPixelRatio(1); this.renderer.outputColorSpace=THREE.SRGBColorSpace; this.renderer.shadowMap.enabled=true;
    this.root=new THREE.Group(); this.scene.add(this.root); this.wood=new THREE.MeshStandardMaterial({color:0x8b6649,roughness:.7}); this.leaf=new THREE.MeshPhysicalMaterial({color:0x5b9d60,roughness:.6,side:THREE.DoubleSide});
    this.scene.add(new THREE.HemisphereLight(0xdff7e9,0x17251d,2.1)); const key=new THREE.DirectionalLight(0xfff0ce,3.2); key.position.set(4,7,3); key.castShadow=true; this.scene.add(key);
    const ground=new THREE.Mesh(new THREE.CircleGeometry(3.8,64),new THREE.MeshStandardMaterial({color:0x10241d,roughness:1})); ground.rotation.x=-Math.PI/2; ground.receiveShadow=true; this.scene.add(ground);
    this.lastKey=''; this.clock=new THREE.Clock(); this.resize(); addEventListener('resize',()=>this.resize()); this.animate();
  }
  resize(){const w=this.device?480:this.canvas.clientWidth||800,h=this.device?480:this.canvas.clientHeight||600; this.renderer.setSize(w,h,false); this.camera.aspect=w/h; this.camera.updateProjectionMatrix()}
  clear(){while(this.root.children.length){const o=this.root.children.pop(); o.geometry?.dispose()}}
  cylinder(a,b,r,material){const d=b.clone().sub(a),m=new THREE.Mesh(new THREE.CylinderGeometry(r*.72,r,Math.max(.01,d.length()),7),material); m.position.copy(a).add(b).multiplyScalar(.5); m.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0),d.clone().normalize()); m.castShadow=true; return m}
  update(state){
    this.state=state; const key=`${state.structure.branches.length}:${state.structure.leaves.length}`; if(key!==this.lastKey){this.rebuild(state);this.lastKey=key}
    const a=state.appearance; this.leaf.color.setHSL(a.hue/360,a.saturation,a.brightness); this.leaf.roughness=1-a.surface_gloss; this.wood.color.setHSL(.08,.35,.22+.12*a.luminosity); this.targetScale=.86+.18*state.growth.maturity;
  }
  rebuild(state){this.clear(); const pos=new Map(); const trunkStart=new THREE.Vector3(0,0,0),trunkEnd=new THREE.Vector3(0,3.4*state.growth.branch_length_scale,0); this.root.add(this.cylinder(trunkStart,trunkEnd,.18*state.growth.trunk_thickness_scale,this.wood)); pos.set(null,{a:trunkStart,b:trunkEnd});
    for(const b of state.structure.branches){const parent=pos.get(b.parent_id)||pos.get(null); const start=parent.a.clone().lerp(parent.b,b.attachment); const dir=new THREE.Vector3(...b.direction).normalize(); const end=start.clone().addScaledVector(dir,b.length*b.growth_progress*2.1); pos.set(b.branch_id,{a:start,b:end}); this.root.add(this.cylinder(start,end,b.radius,this.wood))}
    const geo=new THREE.SphereGeometry(.12,8,5); for(const l of state.structure.leaves){const branch=pos.get(l.branch_id); if(!branch)continue; const p=branch.a.clone().lerp(branch.b,l.attachment); const leaf=new THREE.Mesh(geo,this.leaf); leaf.position.copy(p); leaf.scale.set(l.scale*1.35,l.scale*.42,l.scale*.72); leaf.rotation.set(l.orientation[0],l.orientation[1],l.orientation[2]); leaf.castShadow=true; this.root.add(leaf)}
  }
  animate(){requestAnimationFrame(()=>this.animate()); const t=this.clock.getElapsedTime(); this.root.rotation.y=.18*Math.sin(t*.12); this.root.rotation.z=.008*Math.sin(t*.7); if(this.state){this.root.scale.lerp(new THREE.Vector3(this.targetScale,this.targetScale,this.targetScale),.035); this.leaf.roughness=THREE.MathUtils.lerp(this.leaf.roughness,1-this.state.appearance.surface_gloss,.05)} this.renderer.render(this.scene,this.camera)}
  capture(type='image/jpeg',quality=.82){return new Promise(resolve=>this.canvas.toBlob(resolve,type,quality))}
}
