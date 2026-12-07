import test from 'node:test';
import assert from 'node:assert/strict';
import {mapPondState} from '../src/pond/pondMapping.js';

const base={features:{G02:.2,G03:.3,G05:.4,G06:.5,G07:.6,A01:.7,A02:.4,A03:.8,A04:.2,A05:.9,A06:1,A09:.35},feature_quality:{},growth:{maturity:.42},fusion:{growth_quality:.8,appearance_quality:.7},activity:{predicted_class:null,data_quality:'not_connected'}};
test('uses existing selected factors without treating A09 as HR',()=>{const m=mapPondState(base);assert.equal(m.growth.sleep,.2);assert.equal(m.appearance.sleep,.35);assert.equal(m.appearance.heartRateAvailable,false);assert.equal(m.appearance.heartRateDeviation,.22)});
test('uses optional A08 only when quality is valid',()=>{const state=structuredClone(base);state.features.A08=.9;state.feature_quality.A08=.8;const m=mapPondState(state);assert.equal(m.appearance.heartRateAvailable,true);assert.equal(m.appearance.heartRateDeviation,.9)});
test('manual factors are reversible and do not mutate source state',()=>{const before=JSON.stringify(base),m=mapPondState(base,{G02:1,maturity:.9});assert.equal(m.growth.sleep,1);assert.equal(m.growth.maturity,.9);assert.equal(JSON.stringify(base),before)});
