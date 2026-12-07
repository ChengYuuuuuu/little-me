import {SpriteRenderer} from './sprite/SpriteRenderer.js';
import {cloneScene} from './sprite/defaultScene.js';
export async function createEvidence(root,scenario='baseline'){
  root.innerHTML='<canvas id="evidence" width="480" height="480"></canvas>';const renderer=new SpriteRenderer(document.querySelector('#evidence'),{scene:cloneScene(),internalResolution:480});
  await renderer.ready;renderer.setPaused(true);const value=scenario==='low'?0:scenario==='high'?1:.5;
  const state={timestamp_utc:'2030-01-01T00:00:00Z',features:{G02:.5,G03:.5,G05:.5,G06:.5,G07:.5,A01:.5,A02:.5,A03:.3,A04:.7,A05:.5,A06:1,A09:.5,P01:value,P02:value,P03:value,P04:value,P05:value,P06:value},feature_quality:{G02:1,G03:1,G05:1,G06:1,G07:1,A01:1,A02:1,A03:1,A04:1,A05:1,A06:1,A09:1,P01:1,P02:1,P03:1,P04:1,P05:1,P06:1},growth:{maturity:.6},fusion:{growth_quality:1,appearance_quality:1},vitality:{value,quality:'available'},activity:{predicted_class:'Unknown',data_quality:'synthetic'}};
  renderer.updateState(state,{});renderer.waterHydration=.7;renderer.vegetationHealth=value;renderer.draw(0);window.__evidence={scenario,state,mapped:renderer.mapped,transforms:Object.fromEntries(renderer.scene.instances.map(i=>[i.id,renderer.dataTransform(i)]))};document.body.dataset.ready='true';return renderer;
}
