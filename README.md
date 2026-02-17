# txdecode

EVM Transaction Decoder - decode calldata, events, and internal traces for Ethereum transactions.

## Features

- 🔍 **Decode calldata** - Look up function signatures via 4byte.directory
- 📝 **Decode event logs** - Identify emitted events with their signatures
- 🔗 **Internal call traces** - View nested contract calls (requires trace-enabled RPC)
- ⛓️ **Multi-chain support** - ETH, Polygon, Base, Arbitrum, Optimism, Sepolia
- 🎨 **Pretty terminal output** - Colored, formatted output for readability
- 📊 **JSON output** - Machine-readable format for scripting

## Installation

```bash
# Clone and install
git clone https://github.com/glaucon905-dev/tx-decoder.git
cd tx-decoder
pip install -e .

# Or install directly
pip install git+https://github.com/glaucon905-dev/tx-decoder.git
```

## Usage

### Basic Transaction Decode

```bash
# Decode a mainnet transaction
txdecode 0x5c504ed432cb51138bcf09aa5e8a410dd4a1e204ef84bfed1be16dfba1b22060

# Decode on a different chain
txdecode 0xabc123... --chain polygon
txdecode 0xabc123... --chain arbitrum
txdecode 0xabc123... --chain base
```

### Output Formats

```bash
# Pretty terminal output (default)
txdecode 0xabc123...

# JSON output for scripting
txdecode 0xabc123... --json

# Include internal call traces (requires debug RPC access)
txdecode 0xabc123... --trace
```

### Signature Lookups

```bash
# Look up a function selector
txdecode selector 0xa9059cbb
# Output: transfer(address,uint256)

# Look up an event topic
txdecode event 0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef
# Output: Transfer(address,address,uint256)
```

### List Supported Chains

```bash
txdecode chains
```

## Example Output

```
══════════════════════════════════════════════════════════════════════
  TRANSACTION DECODED
══════════════════════════════════════════════════════════════════════

  Hash:    0x5c504ed432cb51138bcf09aa5e8a410dd4a1e204ef84bfed1be16dfba1b22060
  Chain:   Ethereum Mainnet
  Status:  Success
  Block:   46147

  From:    0xa1e4380a3b1f749673e270229993ee55f35663b4
  To:      0x5df9b87991262f6ba471f09758cde1c0fc1de734

  Value:   31.337 ETH
  Gas Used: 21,000
  Gas Price: 50.00 gwei
  Nonce:   0

──────────────────────────────────────────────────────────────────────
  CALLDATA
──────────────────────────────────────────────────────────────────────

  Selector:  
  Function:  (transfer/empty)
  Raw:       0x

══════════════════════════════════════════════════════════════════════
```

## API

You can also use txdecode as a library:

```python
from txdecode import decode_transaction, lookup_selector

# Decode a transaction
tx = decode_transaction(
    "0xabc123...",
    chain="eth",
    include_trace=True
)

print(tx.decoded_input.signature)  # e.g., "transfer(address,uint256)"
print(tx.logs)  # List of decoded logs

# Look up a selector
sigs = lookup_selector("0xa9059cbb")
print(sigs)  # ["transfer(address,uint256)"]
```

## Supported Chains

| Chain | ID | Flag |
|-------|---:|------|
| Ethereum Mainnet | 1 | `--chain eth` |
| Polygon | 137 | `--chain polygon` |
| Base | 8453 | `--chain base` |
| Arbitrum One | 42161 | `--chain arbitrum` |
| Optimism | 10 | `--chain optimism` |
| Sepolia Testnet | 11155111 | `--chain sepolia` |

## Requirements

- Python 3.10+
- No external dependencies (uses stdlib urllib)

## License

MIT
