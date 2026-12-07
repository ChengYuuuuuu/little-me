const clamp=(v,d=.5)=>Number.isFinite(Number(v))?Math.max(0,Math.min(1,Number(v))):d;
const valid=(state,key)=>state?.features?.[key]!=null&&clamp(state?.feature_quality?.[key],0)>.05;

export function mapPondState(state,manual={}){
  const f=state?.features||{},a=state?.activity||{},m=(key,fallback=.5)=>manual[key]??clamp(f[key],fallback), maturity=manual.maturity??clamp(state?.growth?.maturity,.08);
  const hrAvailable=valid(state,'A08'),hr=hrAvailable?m('A08'):.22;
  return {
    growth:{sleep:m('G02'),layoutDeviation:m('G03'),sun:m('G05'),temperature:m('G06'),rain:m('G07'),maturity},
    appearance:{temperature:m('A01'),temperatureTrend:m('A02'),cloud:m('A03'),rain:m('A04'),sun:m('A05'),daylight:m('A06'),sleep:m('A09'),heartRateDeviation:hr,heartRateAvailable:hrAvailable},
    physical:{steps:m('P01'),average:m('P02'),minutes:m('P03'),regularity:m('P06'),vitality:manual.vitality??clamp(state?.vitality?.value,1)},
    activity:{kind:a.predicted_class||a.activity_state||'Unknown',confidence:clamp(a.confidence,0),quality:a.data_quality||'not_connected'},
    quality:{growth:clamp(state?.fusion?.growth_quality,0),appearance:clamp(state?.fusion?.appearance_quality,0)},timestamp:state?.timestamp_utc
  };
}
