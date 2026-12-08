const colour=()=>({brightness:100,contrast:100,saturation:100,hue:0,temperature:0,tint:'#ffffff',tintStrength:0,opacity:100});
const shadow=()=>({blendMode:'multiply',contact:true,contactColour:'#6e6678',contactOpacity:.5,contactWidth:1,contactHeight:.23,contactX:0,contactY:5,contactSoftness:2,cast:false,castLength:18,castDirection:135,linkDirection:true,castOpacity:.5,castSoftness:2,castColour:'#6b6478',projectionScale:.75});
const local=()=>({highlightIntensity:0,highlightColour:'#fff4d6',shadowTint:'#6d6684',shadowIntensity:0,directionalStrength:0});
const item=(id,assetId,x,y,w,h,z,extra={})=>({id,name:id,assetId,x,y,width:w,height:h,scale:1,rotation:0,flipX:false,flipY:false,opacity:1,z,anchorX:.5,anchorY:.5,visible:true,locked:false,groupId:null,colour:colour(),shadow:shadow(),local:local(),...extra});
export const LAYERS=['Background','Island Base','Water','Ground Moss','Ground Shadows','Rocks','Moss Clusters','Grass','Flowers','Lily Pads','Water Effects','Bubbles & Steam','Clouds','Rain'];
const DENSITY_EXPANSION=[
  item('moss-ground-c','moss_patch',218,308,65,33,32,{densityTier:'high',rotation:-8}),item('moss-ground-d','moss_patch',278,178,58,29,33,{densityTier:'high',rotation:10,flipX:true}),
  item('moss-c','moss_cluster',205,174,42,36,62,{densityTier:'high',flipX:true}),item('moss-d','moss_cluster',293,306,39,34,63,{densityTier:'high'}),
  item('grass-d','grass',222,326,39,31,73,{densityTier:'high',flipX:true}),item('grass-e','grass',285,177,36,28,74,{densityTier:'high'}),item('grass-f','grass',371,294,32,25,75,{densityTier:'high',flipX:true}),item('grass-g','grass',126,320,34,27,76,{densityTier:'high'}),
  item('flower-c','flower',194,278,39,30,82,{densityTier:'high',flipX:true}),item('flower-d','flower',291,286,37,29,83,{densityTier:'high'}),item('flower-e','flower',365,245,34,27,84,{densityTier:'high',flipX:true}),
  item('lily-c','lily_pad',240,199,32,21,92,{densityTier:'high'}),item('lily-d','lily_pad',253,251,29,19,93,{densityTier:'high',flipX:true})
];
export const DEFAULT_SCENE={schemaVersion:'2.3',renderer:'canvas2d-sprite',seed:71003,internalResolution:480,background:'#ffffff',instances:[
  item('island-main','terrain_base',240,252,410,277,10,{locked:true,shadow:{...shadow(),contact:false,cast:false}}),
  item('water-main','water',240,220,292,185,20,{locked:true,shadow:{...shadow(),contact:false,cast:false}}),
  item('water-dry-stage','small_water',240,225,174,80,21,{locked:true,shadow:{...shadow(),contact:false,cast:false}}),
  item('moss-ground-a','moss_patch',150,285,80,40,30),item('moss-ground-b','moss_patch',326,275,68,34,31,{flipX:true}),
  item('rock-a','rock',116,250,55,43,50),item('rock-b','rock',365,264,48,38,51,{flipX:true}),item('rock-c','rock',310,332,39,31,52),
  item('moss-a','moss_cluster',150,190,47,41,60),item('moss-b','moss_cluster',342,292,43,37,61,{flipX:true}),
  item('grass-a','grass',176,318,43,34,70),item('grass-b','grass',330,188,37,29,71,{flipX:true}),item('grass-c','grass',103,292,34,26,72),
  item('flower-a','flower',143,242,45,35,80),item('flower-b','flower',339,231,40,31,81),
  item('lily-a','lily_pad',204,210,36,23,90),item('lily-b','lily_pad',282,242,31,20,91,{flipX:true}),
  ...DENSITY_EXPANSION,
  item('ripple-activity','ripple',245,226,65,31,100,{visible:false,shadow:{...shadow(),contact:false,cast:false}}),
  item('bubble-geothermal','bubble',303,212,24,31,110,{shadow:{...shadow(),contact:false,cast:false}}),item('steam-geothermal','steam',303,180,22,56,111,{shadow:{...shadow(),contact:false,cast:false}}),
  item('cloud-a','cloud',105,98,82,48,120,{shadow:{...shadow(),contact:false,cast:false}}),item('cloud-b','cloud',380,122,67,39,121,{flipX:true,shadow:{...shadow(),contact:false,cast:false}})
],groups:[],assetDefaults:{},mappingOverrides:{}};
export const cloneScene=()=>structuredClone(DEFAULT_SCENE);
export function migrateScene(input){const scene=structuredClone(input||DEFAULT_SCENE),version=scene.schemaVersion;for(const entry of scene.instances||[]){entry.shadow=entry.shadow||{};entry.shadow.cast=false;if(!['2.1','2.2','2.3'].includes(version)){entry.shadow.blendMode='multiply';entry.shadow.contactOpacity=.5;entry.shadow.castOpacity=.5;entry.shadow.contactSoftness=Math.max(2,Number(entry.shadow.contactSoftness||0));entry.shadow.castSoftness=Math.max(2,Number(entry.shadow.castSoftness||0));entry.shadow.linkDirection=true}}if(!(scene.instances||[]).some(entry=>entry.assetId==='small_water')){const main=(scene.instances||[]).find(entry=>entry.assetId==='water');if(main)scene.instances.push(item('water-dry-stage','small_water',main.x,main.y+5,174,80,main.z+.1,{locked:true,shadow:{...shadow(),contact:false,cast:false}}))}const ids=new Set((scene.instances||[]).map(entry=>entry.id));for(const entry of DENSITY_EXPANSION)if(!ids.has(entry.id))scene.instances.push(structuredClone(entry));scene.schemaVersion='2.3';return scene}

const lighting={ambient:100,direct:100,lightColour:'#fff4da',temperature:0,contrast:100,saturation:100,direction:135,sunElevation:55,transition:1200};
const rain={density:0,maxParticles:120,colour:'#78bcd4',lineLength:12,lineWidth:1,speed:78,angle:28,opacity:.72,spawnX:0,spawnY:0,spawnWidth:480,spawnHeight:480,curve:'linear'};
const water={colour:'#54bdc0',brightness:100,level:.5,highlight:1,rippleFrequency:.5,rippleRadius:28,rippleLifetime:1.4};
export const ENV_PRESETS={
  'Neutral Daylight':{lighting:{...lighting},global:{brightness:100,contrast:100,saturation:100,hue:0},rain:{...rain},water:{...water},overrides:{}},
  Sunny:{lighting:{...lighting,ambient:108,direct:120,temperature:18,lightColour:'#fff0bd'},global:{brightness:108,contrast:104,saturation:108,hue:0},rain:{...rain},water:{...water,brightness:108},overrides:{}},
  Overcast:{lighting:{...lighting,ambient:88,direct:65,temperature:-8,lightColour:'#dfe9ee'},global:{brightness:92,contrast:94,saturation:82,hue:0},rain:{...rain},water:{...water,brightness:88},overrides:{}},
  Rainy:{lighting:{...lighting,ambient:78,direct:52,temperature:-14,lightColour:'#cfdeea'},global:{brightness:84,contrast:92,saturation:76,hue:0},rain:{...rain,density:.78},water:{...water,level:.72,brightness:84},overrides:{}},
  Sunrise:{lighting:{...lighting,ambient:82,direct:80,temperature:36,lightColour:'#ffcaa5',direction:165,sunElevation:18},global:{brightness:96,contrast:102,saturation:110,hue:-4},rain:{...rain},water:{...water},overrides:{}},
  Sunset:{lighting:{...lighting,ambient:72,direct:72,temperature:42,lightColour:'#f7ad98',direction:25,sunElevation:12},global:{brightness:88,contrast:108,saturation:108,hue:-8},rain:{...rain},water:{...water,brightness:90},overrides:{}},
  Night:{lighting:{...lighting,ambient:45,direct:28,temperature:-45,lightColour:'#a8b7e5',sunElevation:-10},global:{brightness:62,contrast:108,saturation:72,hue:8},rain:{...rain},water:{...water,brightness:66},overrides:{}}
};
export function automaticEnvironmentName(state){
  const timestamp=new Date(state?.timestamp_utc),hour=Number.isNaN(timestamp.getTime())?12:timestamp.getUTCHours(),features=state?.features||{},quality=state?.feature_quality||{};
  const valid=key=>features[key]!=null&&Number(quality[key]??1)>.05,rainValue=valid('rain_intensity_normalised')?Number(features.rain_intensity_normalised):0,cloud=valid('A03')?Number(features.A03):.5;
  if(hour<6||hour>=21)return 'Night';
  if(hour<9)return 'Sunrise';
  if(hour>=17)return 'Sunset';
  if(rainValue>=.08)return 'Rainy';
  if(cloud>=.65)return 'Overcast';
  if(cloud<=.32)return 'Sunny';
  return 'Neutral Daylight';
}
