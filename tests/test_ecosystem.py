from state_engine.ecosystem import EcosystemLifecycle,activity_index,recovery_index

def test_index_weights_and_missing_renormalisation():
    value,quality=recovery_index(1,0,0)
    assert value==0.4 and quality==1
    partial,q=activity_index(active_calories=1,steps=None,activity_duration=None,activity_count=None,distance=None)
    assert partial==1 and q==0.4

def test_five_good_days_reach_peak_independently():
    life=EcosystemLifecycle()
    for day in range(5):life.advance(f"2030-01-{day+1:02d}",.9,.2,.5)
    assert life.state["vegetation_size"]==1
    assert life.state["vegetation_density"]<1

def test_fourteen_observed_bad_days_die_but_missing_does_not():
    life=EcosystemLifecycle()
    for day in range(14):life.advance(f"2030-01-{day+1:02d}",None,None,.5)
    assert life.state["alive"]
    life=EcosystemLifecycle()
    for day in range(14):life.advance(f"2030-02-{day+1:02d}",0,0,.5)
    assert not life.state["alive"]
    assert life.state["vegetation_size"] > 0
    assert life.state["vegetation_density"] > 0

def test_revival_starts_small():
    life=EcosystemLifecycle({"alive":False,"vegetation_size":0,"vegetation_density":0})
    life.advance("2030-03-01",.9,.9,.5)
    assert life.state["alive"]
    assert .05 <= life.state["vegetation_size"] < .5
    assert .05 <= life.state["vegetation_density"] < .5

def test_fourteen_days_show_clear_wither_and_peak_ranges():
    withering=EcosystemLifecycle()
    wither_values=[]
    for day in range(14):
        withering.advance(f"2030-04-{day+1:02d}",0,0,.5)
        wither_values.append((withering.state["vegetation_size"],withering.state["vegetation_density"]))
    assert wither_values[2] == (.5,.5)
    assert withering.state["withered"]
    assert wither_values[4][0] < .5
    assert wither_values[4][1] < .5
    assert wither_values[-2][0] == .05
    assert wither_values[-2][1] == .05
    assert not withering.state["alive"]
    assert wither_values[-1] == (.05,.05)

    flourishing=EcosystemLifecycle()
    flourish_values=[]
    for day in range(5):
        flourishing.advance(f"2030-05-{day+1:02d}",1,1,.5)
        flourish_values.append((flourishing.state["vegetation_size"],flourishing.state["vegetation_density"]))
    assert flourish_values[1][0] > .75
    assert flourish_values[1][1] > .75
    assert flourish_values[-1] == (1.,1.)

def test_activity_threshold_treats_point_three_five_as_sustained_movement():
    life=EcosystemLifecycle()
    for day in range(5): life.advance(f"2030-06-{day+1:02d}",.8,.35,.5)
    assert life.state["activity_streak"]==5
    assert life.state["vegetation_density"]==1
    assert not life.state["withered"]
