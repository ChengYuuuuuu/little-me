export const SPRITE_ASSETS=[
  {id:'terrain_base',file:'terrian_base.png',category:'Island Base',width:586,height:396,alpha:true,alphaMin:0,role:'terrain'},
  {id:'terrain_base_died',file:'terrian_base_died.png',category:'Island Base',width:586,height:397,alpha:true,alphaMin:0,role:'terrain_death',variantOf:'terrain_base',placeable:false},
  {id:'water',file:'water.png',category:'Water',width:417,height:264,alpha:true,alphaMin:0,role:'water'},
  {id:'small_water',file:'small_water.png',category:'Water',width:209,height:96,alpha:true,alphaMin:0,role:'water'},
  {id:'rock',file:'rock.png',category:'Rocks',width:152,height:120,alpha:true,alphaMin:0,role:'ground'},
  {id:'moss_cluster',file:'moss_cluster.png',category:'Moss Clusters',width:140,height:122,alpha:true,alphaMin:0,role:'ground'},
  {id:'moss_patch',file:'moss_patch.png',category:'Ground Moss',width:199,height:100,alpha:true,alphaMin:0,role:'ground'},
  {id:'grass',file:'grass.png',category:'Grass',width:144,height:112,alpha:true,alphaMin:0,role:'vegetation'},
  {id:'flower',file:'flower.png',category:'Flowers',width:165,height:129,alpha:true,alphaMin:0,role:'vegetation'},
  {id:'lily_pad',file:'lily_pad.png',category:'Lily Pads',width:123,height:80,alpha:true,alphaMin:0,role:'water'},
  {id:'grass_died',file:'grass_died.png',category:'Grass',width:144,height:112,alpha:true,alphaMin:0,role:'vegetation_death',variantOf:'grass',placeable:false},
  {id:'flower_died',file:'flower_died.png',category:'Flowers',width:165,height:129,alpha:true,alphaMin:0,role:'vegetation_death',variantOf:'flower',placeable:false},
  {id:'lily_pad_died',file:'lily_pad_died.png',category:'Lily Pads',width:123,height:80,alpha:true,alphaMin:0,role:'vegetation_death',variantOf:'lily_pad',placeable:false},
  {id:'moss_cluster_died',file:'moss_cluster_died.png',category:'Moss Clusters',width:140,height:122,alpha:true,alphaMin:0,role:'vegetation_death',variantOf:'moss_cluster',placeable:false},
  {id:'moss_patch_died',file:'moss_patch_died.png',category:'Ground Moss',width:199,height:100,alpha:true,alphaMin:0,role:'vegetation_death',variantOf:'moss_patch',placeable:false},
  {id:'cloud',file:'cloud.png',category:'Clouds',width:173,height:102,alpha:true,alphaMin:0,role:'atmosphere'},
  {id:'bubble',file:'bubble.png',category:'Bubbles & Steam',width:80,height:103,alpha:true,alphaMin:0,role:'effect'},
  {id:'steam',file:'steam.png',category:'Bubbles & Steam',width:90,height:230,alpha:true,alphaMin:15,role:'effect'},
  {id:'ripple',file:'ripple.png',category:'Water Effects',width:157,height:76,alpha:true,alphaMin:0,role:'effect'},
  {id:'reference',file:'spirit_pic.png',category:'Reference',width:1774,height:887,alpha:true,alphaMin:0,role:'reference',placeable:false}
].map(a=>({...a,path:`/sprites/${a.file}`}));
export const ASSET_BY_ID=Object.fromEntries(SPRITE_ASSETS.map(a=>[a.id,a]));

export class SpriteAssetStore{
  constructor(){this.images=new Map();this.promises=new Map()}
  load(asset){if(this.images.has(asset.id))return Promise.resolve(this.images.get(asset.id));if(this.promises.has(asset.id))return this.promises.get(asset.id);const promise=new Promise((resolve,reject)=>{const image=new Image();image.decoding='async';image.onload=()=>{this.images.set(asset.id,image);resolve(image)};image.onerror=()=>reject(new Error(`Unable to load ${asset.path}`));image.src=`${asset.path}?v=${asset.version||0}`});this.promises.set(asset.id,promise);return promise}
  preload(assets=SPRITE_ASSETS.filter(a=>a.placeable!==false||a.variantOf)){return Promise.all(assets.map(a=>this.load(a)))}
  reload(assetId){const asset=ASSET_BY_ID[assetId];this.images.delete(assetId);this.promises.delete(assetId);asset.version=(asset.version||0)+1;return this.load(asset)}
}
