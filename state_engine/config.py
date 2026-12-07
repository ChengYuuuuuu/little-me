from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
STATE_INPUTS=ROOT/"data"/"state_inputs"
RUNTIME=ROOT/"data"/"runtime_state"
MODEL_VERSION="living-pond-state-v2"
STRUCTURE_VERSION="parametric-topology-v1"
GROWTH_FEATURES=["G02","G03","G05","G06","G07"]
APPEARANCE_FEATURES=["A01","A02","A03","A04","A05","A06","A09"]
ACTIVITY_FEATURES=["P01","P02","P03","P04","P05","P06"]
DEFAULT_WEIGHTS={"G02":.25,"G03":.15,"G05":.25,"G06":.15,"G07":.20,
                 "A01":.18,"A02":.10,"A03":.15,"A04":.16,"A05":.16,"A06":.10,"A09":.15}
