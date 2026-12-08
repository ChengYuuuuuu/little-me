const clamp=(v,d=.5)=>Number.isFinite(Number(v))?Math.max(0,Math.min(1,Number(v))):d;
const valid=(s,k)=>s?.features?.[k]!=null&&clamp(s?.feature_quality?.[k],0)>.05;
export const DEFAULT_MAPPINGS=[
  {id:'environment-cloud',source:'A03 cloud cover',target:'Clouds',property:'brightness/colour',min:0,max:1,curve:'linear',smoothing:.12,enabled:true},
  {id:'environment-solar',source:'solar_radiation_normalised',target:'Lighting + growth rate',property:'intensity/rate',min:0,max:1,curve:'linear',smoothing:.12,enabled:true},
  {id:'environment-temperature',source:'A01 temperature',target:'Environment + flower distribution',property:'warm/cold balance',min:0,max:1,curve:'linear',smoothing:.12,enabled:true},
  {id:'environment-rain',source:'rain_intensity_normalised',target:'Rain',property:'density/ripples',min:0,max:1,curve:'ease',smoothing:.08,enabled:true},
  {id:'environment-water',source:'water_availability',target:'Water',property:'full > small > dry',min:0,max:1,curve:'ease',smoothing:.12,enabled:true},
  {id:'environment-wind',source:'wind_speed_normalised',target:'Vegetation',property:'sway amplitude',min:.25,max:2,curve:'linear',smoothing:.10,enabled:true},
  {id:'environment-time',source:'A06 time of day',target:'Background/lighting',property:'day-night',min:0,max:1,curve:'linear',smoothing:.08,enabled:true},
  {id:'recovery-size',source:'recovery_index + history',target:'All vegetation',property:'size/rate',min:.2,max:1,curve:'ease',smoothing:.12,enabled:true},
  {id:'activity-density',source:'activity_index + history',target:'All vegetation',property:'density/rate',min:.2,max:1,curve:'ease',smoothing:.12,enabled:true},
  {id:'lifecycle',source:'recovery/activity histories',target:'Vegetation + terrain',property:'live/dead crossfade',min:0,max:1,curve:'ease',smoothing:.12,enabled:true},
  {id:'heart-water',source:'heart_rate_normalised',target:'Geothermal steam/bubbles',property:'opacity/count/rate',min:0,max:1,curve:'ease',smoothing:.08,enabled:true}
];
export function mapState(state,manual={}){
  const f=state?.features||{},m=(manualKey,featureKey,d=.5)=>manual[manualKey]??clamp(f[featureKey],d),eco=state?.ecosystem||{};
  const rain=manual.precipitation??(valid(state,'rain_intensity_normalised')?clamp(f.rain_intensity_normalised):null),days=manual.daysWithoutRain??f.days_without_rain,water=manual.daysWithoutRain!=null?clamp(1-manual.daysWithoutRain/7):(valid(state,'water_availability')?clamp(f.water_availability):m('precipitationHistory','A04'));
  const recovery=manual.recoveryIndex??(valid(state,'recovery_index')?clamp(f.recovery_index):null),activityIndex=manual.activityIndex??(valid(state,'activity_index')?clamp(f.activity_index):null),heart=manual.heartRate??(valid(state,'heart_rate_normalised')?clamp(f.heart_rate_normalised):null);
  return {environment:{cloud:m('cloudCover','A03'),solar:manual.solarRadiation??(valid(state,'solar_radiation_normalised')?clamp(f.solar_radiation_normalised):null),temperature:m('temperature','A01'),precipitation:rain,daysWithoutRain:days,waterAvailability:water,wind:m('windSpeed','wind_speed_normalised',0),time:m('timeOfDay','A06')},indices:{recovery,activity:activityIndex},ecosystem:{vegetationSize:manual.vegetationSize??clamp(eco.vegetation_size,recovery??.5),vegetationDensity:manual.vegetationDensity??clamp(eco.vegetation_density,activityIndex??.5),alive:manual.alive??(eco.alive!==false),withered:manual.withered??(eco.withered===true),recoveryStreak:eco.recovery_streak??0,activityStreak:eco.activity_streak??0},heart:{value:heart,available:heart!=null},activity:{kind:state?.activity?.predicted_class||'Unknown / No activity',quality:state?.activity?.data_quality||'not_connected'},timestamp:state?.timestamp_utc,missing:Object.fromEntries(['A03','solar_radiation_normalised','A01','rain_intensity_normalised','water_availability','wind_speed_normalised','A06','recovery_index','activity_index','heart_rate_normalised'].map(k=>[k,!valid(state,k)]))};
}
