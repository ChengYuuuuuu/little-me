export const DEFAULT_SCENE={
  schemaVersion:'1.0',seed:71003,assetMode:'auto',
  camera:{position:[6.9,6.4,8.2],target:[0,0,0],zoom:.95},
  lighting:{keyIntensity:2.5,fillIntensity:1.6},
  instances:[
    {id:'terrain-main',assetId:'island',position:[0,0,0],rotation:[0,0,0],scale:[1,1,1],visible:true},
    {id:'rock-a',assetId:'rock_01',position:[-2.28,.24,.55],rotation:[0,.35,0],scale:[1.15,1.15,1.15],visible:true},
    {id:'rock-b',assetId:'rock_02',position:[2.24,.2,-.22],rotation:[0,-.4,0],scale:[.9,.9,.9],visible:true},
    {id:'rock-c',assetId:'rock_01',position:[1.55,.18,1.52],rotation:[0,1.1,0],scale:[.7,.7,.7],visible:true},
    {id:'moss-a',assetId:'moss_01',position:[-1.86,.27,-.62],rotation:[0,.3,0],scale:[1.2,1.2,1.2],visible:true},
    {id:'moss-b',assetId:'moss_02',position:[1.86,.26,.9],rotation:[0,-.6,0],scale:[.95,.95,.95],visible:true},
    {id:'flower-a',assetId:'flower_01',position:[-1.52,.28,1.28],rotation:[0,.2,0],scale:[1,1,1],visible:true},
    {id:'flower-b',assetId:'flower_02',position:[1.38,.28,-1.38],rotation:[0,-.2,0],scale:[.9,.9,.9],visible:true},
    {id:'sprout-a',assetId:'sprout_01',position:[-.62,.28,1.72],rotation:[0,.4,0],scale:[1.05,1.05,1.05],visible:true},
    {id:'sprout-b',assetId:'sprout_01',position:[2.02,.28,.26],rotation:[0,-.7,0],scale:[.82,.82,.82],visible:true},
    {id:'grass-a',assetId:'grass_01',position:[-2.05,.28,-1.05],rotation:[0,.4,0],scale:[1,1,1],visible:true},
    {id:'grass-b',assetId:'grass_01',position:[.98,.28,1.68],rotation:[0,-.5,0],scale:[.85,.85,.85],visible:true},
    {id:'lily-a',assetId:'lily_pad',position:[-.62,.25,.12],rotation:[0,.4,0],scale:[1,1,1],visible:true},
    {id:'lily-b',assetId:'lily_pad',position:[.72,.25,-.34],rotation:[0,-.7,0],scale:[.8,.8,.8],visible:true},
    {id:'cloud-a',assetId:'cloud_01',position:[-2.9,3.15,-1.55],rotation:[0,.15,0],scale:[1.05,1.05,1.05],visible:true},
    {id:'cloud-b',assetId:'cloud_02',position:[2.65,3.55,-.8],rotation:[0,-.2,0],scale:[.8,.8,.8],visible:true}
  ]
};
export const cloneScene=()=>structuredClone(DEFAULT_SCENE);
