# rtl-bridge-mcp v0.1.0

Hardware-Software Bridge MCP Server connecting AIMesh software skills with aimesh-rtl-core v0.2.0 (5W INT8 sparse LPU + 1-clock SAFE_HALT).

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    AIMesh MCP Layer                         │
├──────────┬──────────┬──────────┬──────────┬──────────┬──────┤
│ aimesh   │ cpu-     │ memflow- │ cache-   │ thermal- │ infer│
│ mcp      │ clockwork│ rebalancer│sculptor │ shepherd │ence-│
│ (free)   │ ($5/mo)  │ ($5/mo)  │ ($5/mo)  │ ($5/mo)  │ dedup│
│          │          │          │          │          │($5/mo)
└──────────┴──────────┴──────────┴──────────┴──────────┴──────┘
                           ▲
                           │ MCP Protocol
                           ▼
┌─────────────────────────────────────────────────────────────┐
│         rtl-bridge-mcp v0.1.0 (THIS PROJECT)                │
├─────────────────────────────────────────────────────────────┤
│  • rtl_simulate (cycle-accurate RTL bridge)                  │
│  • safe_halt_verify (1-clock SAFE_HALT interlock)           │
│  • vcd_analyze (waveform parsing)                           │
│  • power_estimate (5W constraint validation)                │
│  • cache_query (state.json reflection)                      │
└─────────────────────────────────────────────────────────────┘
                           ▲
                           │ Subprocess (iverilog/vvp/yosys)
                           │ or Fallback Simulator
                           ▼
┌─────────────────────────────────────────────────────────────┐
│              aimesh-rtl-core v0.2.0                          │
├─────────────────────────────────────────────────────────────┤
│  • 5W INT8 Sparse Multiply-Accumulate Core                  │
│  • 1-Clock SAFE_HALT Safety Interlock                       │
│  • Verilog RTL (iverilog/yosys verified)                    │
└─────────────────────────────────────────────────────────────┘
```

## SAFE_HALT Hardware-Software Interlock

Every state-mutating operation enforces SAFE_HALT check:

```python
def safe_halt_verify(rtl_state: dict) -> bool:
    """
    Verify 1-clock SAFE_HALT interlock before operation.
    Returns True if safe to proceed, False if halt asserted.
    """
    halt_signal = rtl_state.get('SAFE_HALT', 0)
    if halt_signal == 1:
        return False  # Hardware halt active
    return True
```

**Constraint**: No operation proceeds without SAFE_HALT=0.

## Features

- **Zero External Dependencies**: Python 3 stdlib only (subprocess, sqlite3, json, struct, etc.)
- **Cycle-Accurate Simulation**: Built-in fallback simulator + optional iverilog/vvp/yosys CLI
- **VCD Waveform Analysis**: Parse Verilog Value Change Dump for power/timing validation
- **Power Estimation**: Enforce 5W INT8 sparse core constraint
- **State Persistence**: sqlite3 + state.json for governance ($0.50 threshold)

## Quickstart

### Installation

```bash
git clone https://github.com/kitomori13-png/rtl-bridge-mcp.git
cd rtl-bridge-mcp
python3 -m rtl_bridge_mcp --help
```

### MCP Server Launch

```bash
python3 -m rtl_bridge_mcp --port 8765 --rtl-core-path ./aimesh-rtl-core
```

### Example: Simulate + Verify SAFE_HALT

```python
import rtl_bridge_mcp

bridge = rtl_bridge_mcp.RTLBridge(
    rtl_core_path="./aimesh-rtl-core",
    use_iverilog=True  # Auto-fallback if unavailable
)

# Verify SAFE_HALT before operation
if not bridge.safe_halt_verify():
    print("Hardware halt active. Aborting.")
    exit(1)

# Run cycle-accurate simulation
result = bridge.rtl_simulate(
    cycles=1000,
    input_vector={"A": 0xFF, "B": 0x7F}
)

# Analyze waveform
vcd_data = bridge.vcd_analyze(result['vcd_file'])
print(f"Power: {vcd_data['power_mw']} mW (max 5000 mW)")

# Query state
state = bridge.cache_query()
print(f"Governance threshold: ${state['threshold']}")
```

## MCP Skills

### rtl_simulate
Cycle-accurate RTL simulation with optional iverilog/vvp backend.

**Input**: `cycles` (int), `input_vector` (dict)  
**Output**: `vcd_file` (str), `final_state` (dict)

### safe_halt_verify
Check 1-clock SAFE_HALT interlock before state mutation.

**Input**: None  
**Output**: `safe` (bool), `halt_signal` (int)

### vcd_analyze
Parse Verilog Value Change Dump for power/timing metrics.

**Input**: `vcd_file` (str)  
**Output**: `power_mw` (float), `timing_ns` (float), `transitions` (int)

### power_estimate
Validate 5W INT8 sparse core power constraint.

**Input**: `rtl_state` (dict)  
**Output**: `power_mw` (float), `compliant` (bool)

### cache_query
Reflect current state.json for governance decisions.

**Input**: None  
**Output**: `state` (dict), `threshold_usd` (float)

## Sibling Repositories

| Project | Link | Status |
|---------|------|--------|
| aimesh-mcp | https://github.com/kitomori13-png/aimesh-mcp | Live (Free) |
| cpu-clockwork | https://github.com/kitomori13-png/cpu-clockwork | Live ($5/mo) |
| memflow-rebalancer | https://github.com/kitomori13-png/memflow-rebalancer | Live ($5/mo) |
| cache-sculptor | https://github.com/kitomori13-png/cache-sculptor | Live ($5/mo) |
| thermal-shepherd | https://github.com/kitomori13-png/thermal-shepherd | Live ($5/mo) |
| inference-memory-deduplicator | https://github.com/kitomori13-png/inference-memory-deduplicator | Live ($5/mo) |
| aimesh-rtl-core | https://github.com/kitomori13-png/aimesh-rtl-core | v0.2.0 (RTL) |

## Governance

- **Threshold**: $0.50 USD
  - Below: AI auto-execute
  - Above: Human approval required
- **State Reflection**: All decisions logged to `state.json` immediately
- **Capital**: $14.05 (Phase 3 active)

## Constraints

- **Power**: ≤5W INT8 sparse core
- **Safety**: 1-clock SAFE_HALT interlock (mandatory pre-operation)
- **Dependencies**: Python 3 stdlib only
- **External Tools**: Optional iverilog/vvp/yosys (graceful fallback)

## Development

```bash
# Run tests
python3 -m pytest tests/

# Simulate with fallback
python3 -m rtl_bridge_mcp --simulate --cycles 100 --fallback

# Generate VCD
python3 -m rtl_bridge_mcp --vcd-output waveform.vcd
```

## License

MIT (kitomori13-png)

## Contact

- **Owner**: kitomori13-png
- **Phase**: 3 (Active)
- **Agensi.io**: $5/month skill (pending)
