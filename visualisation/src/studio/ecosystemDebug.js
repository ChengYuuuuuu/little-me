import config from '../../config/ecosystem_mapping.json';
const clamp=v=>Math.max(0,Math.min(1,Number(v)));
const peak=h=>{let n=0;for(const v of h){if(v==null)continue;n=v?n+1:0;if(n>=config.lifecycle.peak_streak_days)return true}return false};
export class EcosystemDebugState{
  constructor(){this.reset()}
  reset(){this.day=0;this.size=.5;this.density=.5;this.alive=true;this.withered=false;this.recoveryStreak=0;this.activityStreak=0;this.recoveryLowStreak=0;this.activityLowStreak=0;this.recoveryHistory=[];this.activityHistory=[]}
  advance(recovery,activity,solar){
    this.day++;const r=recovery>=config.recovery.threshold,a=activity>=config.activity.threshold;
    this.recoveryStreak=r?this.recoveryStreak+1:0;this.activityStreak=a?this.activityStreak+1:0;this.recoveryLowStreak=r?0:this.recoveryLowStreak+1;this.activityLowStreak=a?0:this.activityLowStreak+1;
    this.recoveryHistory=[...this.recoveryHistory,r].slice(-config.lifecycle.death_window_days);this.activityHistory=[...this.activityHistory,a].slice(-config.lifecycle.death_window_days);
    const death=h=>h.length===config.lifecycle.death_window_days&&!peak(h);if(death(this.recoveryHistory)||death(this.activityHistory))this.alive=false;
    this.withered=!this.alive||this.recoveryLowStreak>=config.lifecycle.wither_after_low_days||this.activityLowStreak>=config.lifecycle.wither_after_low_days;
    if(!this.alive&&r&&a){this.alive=true;this.withered=false;this.size=config.lifecycle.revival_size;this.density=config.lifecycle.revival_density;this.recoveryLowStreak=0;this.activityLowStreak=0}
    if(this.alive){const rate=config.lifecycle.base_daily_rate*(.65+.7*clamp(solar)),grace=config.lifecycle.decay_grace_days;for(const [key,value,threshold,high,streak,lowStreak,min] of [['size',recovery,config.recovery.threshold,config.recovery.high_threshold,this.recoveryStreak,this.recoveryLowStreak,config.lifecycle.minimum_size],['density',activity,config.activity.threshold,config.activity.high_threshold,this.activityStreak,this.activityLowStreak,config.lifecycle.minimum_density]]){if(value<threshold&&lowStreak<=grace)continue;const target=value>=threshold?1:min,speed=value>=threshold?rate*(.35+.65*clamp((value-threshold)/Math.max(.001,high-threshold))):rate*(.25+.75*Math.abs(value-threshold)/Math.max(threshold,1-threshold));this[key]=clamp(this[key]+Math.max(-speed,Math.min(speed,target-this[key])));if(streak>=config.lifecycle.peak_streak_days)this[key]=1}}else{this.size=Math.max(this.size,config.lifecycle.minimum_size);this.density=Math.max(this.density,config.lifecycle.minimum_density)}
  }
  view(){return {day:this.day,vegetationSize:this.size,vegetationDensity:this.density,alive:this.alive,withered:this.withered,recoveryStreak:this.recoveryStreak,activityStreak:this.activityStreak}}
}
