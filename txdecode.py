#!/usr/bin/env python3
"""
txdecode - EVM Transaction Decoder

Decode Ethereum transactions: calldata, event logs, internal calls, and traces.
Supports multiple chains: ETH, Polygon, Base, Arbitrum.

Usage:
    txdecode 0xabc123...                    # Decode tx on mainnet
    txdecode 0xabc123... --chain polygon    # Decode on Polygon
    txdecode 0xabc123... --json             # Output as JSON
    txdecode 0xabc123... --trace            # Include internal traces
"""

import argparse
import json
import sys
from dataclasses import dataclass, asdict
from typing import Optional
import urllib.request
import urllib.error

# Chain configurations
CHAINS = {
    "eth": {
        "name": "Ethereum Mainnet",
        "rpc": "https://eth.drpc.org",
        "chain_id": 1,
    },
    "polygon": {
        "name": "Polygon",
        "rpc": "https://polygon.drpc.org", 
        "chain_id": 137,
    },
    "base": {
        "name": "Base",
        "rpc": "https://base.drpc.org",
        "chain_id": 8453,
    },
    "arbitrum": {
        "name": "Arbitrum One",
        "rpc": "https://arbitrum.drpc.org",
        "chain_id": 42161,
    },
    "optimism": {
        "name": "Optimism",
        "rpc": "https://optimism.drpc.org",
        "chain_id": 10,
    },
    "sepolia": {
        "name": "Sepolia Testnet",
        "rpc": "https://ethereum-sepolia-rpc.publicnode.com",
        "chain_id": 11155111,
    },
}

# Signature cache
_sig_cache: dict[str, list[str]] = {}


@dataclass
class DecodedParam:
    name: str
    type: str
    value: str


@dataclass
class DecodedCall:
    selector: str
    signature: Optional[str]
    function_name: Optional[str]
    raw_calldata: str
    decoded_params: Optional[list[DecodedParam]] = None


@dataclass
class DecodedLog:
    address: str
    topics: list[str]
    data: str
    event_signature: Optional[str] = None
    event_name: Optional[str] = None
    decoded_params: Optional[list[DecodedParam]] = None


@dataclass
class InternalCall:
    type: str  # CALL, DELEGATECALL, STATICCALL, CREATE, CREATE2
    from_addr: str
    to_addr: str
    value: str
    gas: str
    input_data: str
    output_data: Optional[str] = None
    error: Optional[str] = None
    decoded: Optional[DecodedCall] = None


@dataclass
class DecodedTransaction:
    tx_hash: str
    chain: str
    status: str
    block_number: int
    from_addr: str
    to_addr: Optional[str]
    value_wei: str
    value_eth: str
    gas_used: int
    gas_price_gwei: float
    nonce: int
    decoded_input: Optional[DecodedCall] = None
    logs: list[DecodedLog] = None
    internal_calls: list[InternalCall] = None
    error: Optional[str] = None


def rpc_call(rpc_url: str, method: str, params: list) -> dict:
    """Make a JSON-RPC call."""
    payload = {
        "jsonrpc": "2.0",
        "method": method,
        "params": params,
        "id": 1,
    }
    
    req = urllib.request.Request(
        rpc_url,
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "User-Agent": "txdecode/0.1",
        },
    )
    
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = json.loads(resp.read())
            if "error" in result:
                raise Exception(f"RPC error: {result['error']}")
            return result.get("result")
    except urllib.error.URLError as e:
        raise Exception(f"RPC connection error: {e}")


def lookup_selector(selector: str) -> list[str]:
    """Look up function signature from 4byte.directory."""
    if selector in _sig_cache:
        return _sig_cache[selector]
    
    # Clean selector
    sel = selector.lower()
    if sel.startswith("0x"):
        sel = sel[2:]
    sel = sel[:8]  # First 4 bytes only
    
    url = f"https://www.4byte.directory/api/v1/signatures/?hex_signature=0x{sel}"
    
    try:
        req = urllib.request.Request(url, headers={
            "Accept": "application/json",
            "User-Agent": "txdecode/0.1",
        })
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())
            # Sort by ID (lower = older = more likely to be canonical)
            results = sorted(data.get("results", []), key=lambda r: r.get("id", 0))
            sigs = [r["text_signature"] for r in results]
            _sig_cache[selector] = sigs
            return sigs
    except Exception:
        return []


def lookup_event_topic(topic: str) -> list[str]:
    """Look up event signature from 4byte.directory."""
    if topic in _sig_cache:
        return _sig_cache[topic]
    
    # Clean topic
    t = topic.lower()
    if t.startswith("0x"):
        t = t[2:]
    
    url = f"https://www.4byte.directory/api/v1/event-signatures/?hex_signature=0x{t}"
    
    try:
        req = urllib.request.Request(url, headers={
            "Accept": "application/json",
            "User-Agent": "txdecode/0.1",
        })
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())
            # Sort by ID (lower = older = more likely to be canonical)
            results = sorted(data.get("results", []), key=lambda r: r.get("id", 0))
            sigs = [r["text_signature"] for r in results]
            _sig_cache[topic] = sigs
            return sigs
    except Exception:
        return []


def decode_calldata(data: str) -> DecodedCall:
    """Decode transaction calldata."""
    if not data or data == "0x":
        return DecodedCall(
            selector="",
            signature=None,
            function_name="(transfer/empty)",
            raw_calldata="0x",
        )
    
    # Get selector (first 4 bytes)
    if data.startswith("0x"):
        data = data[2:]
    
    if len(data) < 8:
        return DecodedCall(
            selector="0x" + data,
            signature=None,
            function_name=None,
            raw_calldata="0x" + data,
        )
    
    selector = "0x" + data[:8]
    signatures = lookup_selector(selector)
    
    sig = signatures[0] if signatures else None
    func_name = sig.split("(")[0] if sig else None
    
    return DecodedCall(
        selector=selector,
        signature=sig,
        function_name=func_name,
        raw_calldata="0x" + data,
    )


def decode_log(log: dict) -> DecodedLog:
    """Decode a transaction log/event."""
    topics = log.get("topics", [])
    data = log.get("data", "0x")
    address = log.get("address", "")
    
    event_sig = None
    event_name = None
    
    if topics:
        # First topic is the event signature hash (for non-anonymous events)
        event_sigs = lookup_event_topic(topics[0])
        if event_sigs:
            event_sig = event_sigs[0]
            event_name = event_sig.split("(")[0]
    
    return DecodedLog(
        address=address,
        topics=topics,
        data=data,
        event_signature=event_sig,
        event_name=event_name,
    )


def format_address(addr: str) -> str:
    """Format address with checksum."""
    if not addr:
        return ""
    addr = addr.lower()
    if addr.startswith("0x"):
        addr = addr[2:]
    return "0x" + addr


def wei_to_eth(wei: int | str) -> str:
    """Convert wei to ETH string."""
    if isinstance(wei, str):
        wei = int(wei, 16) if wei.startswith("0x") else int(wei)
    eth = wei / 1e18
    if eth == 0:
        return "0"
    elif eth < 0.0001:
        return f"{eth:.18f}".rstrip("0").rstrip(".")
    else:
        return f"{eth:.6f}".rstrip("0").rstrip(".")


def get_transaction(rpc_url: str, tx_hash: str) -> dict:
    """Get transaction data."""
    return rpc_call(rpc_url, "eth_getTransactionByHash", [tx_hash])


def get_receipt(rpc_url: str, tx_hash: str) -> dict:
    """Get transaction receipt."""
    return rpc_call(rpc_url, "eth_getTransactionReceipt", [tx_hash])


def get_trace(rpc_url: str, tx_hash: str) -> list[InternalCall]:
    """Get internal transaction traces using debug_traceTransaction."""
    try:
        # Try callTracer first (most common)
        result = rpc_call(rpc_url, "debug_traceTransaction", [
            tx_hash,
            {"tracer": "callTracer", "tracerConfig": {"onlyTopCall": False}}
        ])
        
        if result:
            return parse_call_trace(result)
    except Exception:
        pass
    
    # Try trace_transaction (Parity/Erigon style)
    try:
        result = rpc_call(rpc_url, "trace_transaction", [tx_hash])
        if result:
            return parse_parity_trace(result)
    except Exception:
        pass
    
    return []


def parse_call_trace(trace: dict, depth: int = 0) -> list[InternalCall]:
    """Parse Geth callTracer output."""
    calls = []
    
    call_type = trace.get("type", "CALL")
    from_addr = format_address(trace.get("from", ""))
    to_addr = format_address(trace.get("to", ""))
    value = trace.get("value", "0x0")
    gas = trace.get("gas", "0x0")
    input_data = trace.get("input", "0x")
    output_data = trace.get("output", "0x")
    error = trace.get("error")
    
    decoded = None
    if input_data and input_data != "0x":
        decoded = decode_calldata(input_data)
    
    # Skip the top-level call (that's the main tx)
    if depth > 0:
        calls.append(InternalCall(
            type=call_type,
            from_addr=from_addr,
            to_addr=to_addr,
            value=value,
            gas=gas,
            input_data=input_data,
            output_data=output_data,
            error=error,
            decoded=decoded,
        ))
    
    # Recurse into nested calls
    for subcall in trace.get("calls", []):
        calls.extend(parse_call_trace(subcall, depth + 1))
    
    return calls


def parse_parity_trace(traces: list) -> list[InternalCall]:
    """Parse Parity/Erigon trace_transaction output."""
    calls = []
    
    for trace in traces:
        action = trace.get("action", {})
        result = trace.get("result", {})
        
        call_type = trace.get("type", "call").upper()
        if call_type == "CALL":
            call_type = action.get("callType", "CALL").upper()
        
        from_addr = format_address(action.get("from", ""))
        to_addr = format_address(action.get("to", ""))
        value = action.get("value", "0x0")
        gas = action.get("gas", "0x0")
        input_data = action.get("input", "0x")
        output_data = result.get("output", "0x")
        error = trace.get("error")
        
        decoded = None
        if input_data and input_data != "0x":
            decoded = decode_calldata(input_data)
        
        # Skip trace depth 0 (main tx)
        if trace.get("traceAddress", []):
            calls.append(InternalCall(
                type=call_type,
                from_addr=from_addr,
                to_addr=to_addr,
                value=value,
                gas=gas,
                input_data=input_data,
                output_data=output_data,
                error=error,
                decoded=decoded,
            ))
    
    return calls


def decode_transaction(tx_hash: str, chain: str = "eth", include_trace: bool = False) -> DecodedTransaction:
    """Decode a full transaction."""
    if chain not in CHAINS:
        raise ValueError(f"Unknown chain: {chain}. Supported: {list(CHAINS.keys())}")
    
    chain_config = CHAINS[chain]
    rpc_url = chain_config["rpc"]
    
    # Get transaction
    tx = get_transaction(rpc_url, tx_hash)
    if not tx:
        raise Exception(f"Transaction not found: {tx_hash}")
    
    # Get receipt
    receipt = get_receipt(rpc_url, tx_hash)
    if not receipt:
        raise Exception(f"Receipt not found (tx may be pending): {tx_hash}")
    
    # Decode calldata
    decoded_input = decode_calldata(tx.get("input", "0x"))
    
    # Decode logs
    logs = [decode_log(log) for log in receipt.get("logs", [])]
    
    # Get traces if requested
    internal_calls = []
    if include_trace:
        internal_calls = get_trace(rpc_url, tx_hash)
    
    # Parse values
    status_hex = receipt.get("status", "0x1")
    status = "Success" if status_hex == "0x1" else "Failed"
    
    block_number = int(receipt.get("blockNumber", "0x0"), 16)
    gas_used = int(receipt.get("gasUsed", "0x0"), 16)
    gas_price = int(tx.get("gasPrice", "0x0"), 16)
    gas_price_gwei = gas_price / 1e9
    
    value_wei = tx.get("value", "0x0")
    value_int = int(value_wei, 16) if isinstance(value_wei, str) else value_wei
    
    nonce = int(tx.get("nonce", "0x0"), 16)
    
    return DecodedTransaction(
        tx_hash=tx_hash,
        chain=chain_config["name"],
        status=status,
        block_number=block_number,
        from_addr=format_address(tx.get("from", "")),
        to_addr=format_address(tx.get("to", "")),
        value_wei=str(value_int),
        value_eth=wei_to_eth(value_int),
        gas_used=gas_used,
        gas_price_gwei=gas_price_gwei,
        nonce=nonce,
        decoded_input=decoded_input,
        logs=logs,
        internal_calls=internal_calls,
        error=receipt.get("revertReason"),
    )


# ============ Output Formatting ============

COLORS = {
    "reset": "\033[0m",
    "bold": "\033[1m",
    "dim": "\033[2m",
    "red": "\033[31m",
    "green": "\033[32m",
    "yellow": "\033[33m",
    "blue": "\033[34m",
    "magenta": "\033[35m",
    "cyan": "\033[36m",
}


def c(text: str, color: str) -> str:
    """Colorize text if stdout is a tty."""
    if sys.stdout.isatty():
        return f"{COLORS.get(color, '')}{text}{COLORS['reset']}"
    return text


def print_transaction(tx: DecodedTransaction):
    """Pretty print a decoded transaction."""
    print()
    print(c("═" * 70, "dim"))
    print(c("  TRANSACTION DECODED", "bold"))
    print(c("═" * 70, "dim"))
    print()
    
    # Basic info
    print(f"  {c('Hash:', 'cyan')}    {tx.tx_hash}")
    print(f"  {c('Chain:', 'cyan')}   {tx.chain}")
    status_color = "green" if tx.status == "Success" else "red"
    print(f"  {c('Status:', 'cyan')}  {c(tx.status, status_color)}")
    print(f"  {c('Block:', 'cyan')}   {tx.block_number}")
    print()
    
    # Addresses
    print(f"  {c('From:', 'cyan')}    {tx.from_addr}")
    print(f"  {c('To:', 'cyan')}      {tx.to_addr or '(contract creation)'}")
    print()
    
    # Value
    if tx.value_eth != "0":
        print(f"  {c('Value:', 'cyan')}   {c(tx.value_eth + ' ETH', 'yellow')}")
    else:
        print(f"  {c('Value:', 'cyan')}   0 ETH")
    
    # Gas
    print(f"  {c('Gas Used:', 'cyan')} {tx.gas_used:,}")
    print(f"  {c('Gas Price:', 'cyan')}{tx.gas_price_gwei:.2f} gwei")
    print(f"  {c('Nonce:', 'cyan')}    {tx.nonce}")
    print()
    
    # Decoded input
    print(c("─" * 70, "dim"))
    print(c("  CALLDATA", "bold"))
    print(c("─" * 70, "dim"))
    print()
    
    inp = tx.decoded_input
    if inp:
        print(f"  {c('Selector:', 'cyan')}  {inp.selector}")
        if inp.signature:
            print(f"  {c('Function:', 'cyan')}  {c(inp.signature, 'green')}")
        else:
            print(f"  {c('Function:', 'cyan')}  {c('(unknown)', 'yellow')}")
        
        # Show truncated calldata
        raw = inp.raw_calldata
        if len(raw) > 138:  # 0x + 8 selector + 64 first param
            print(f"  {c('Raw:', 'cyan')}       {raw[:74]}...")
        else:
            print(f"  {c('Raw:', 'cyan')}       {raw}")
    print()
    
    # Logs
    if tx.logs:
        print(c("─" * 70, "dim"))
        print(c(f"  EVENTS ({len(tx.logs)} logs)", "bold"))
        print(c("─" * 70, "dim"))
        print()
        
        for i, log in enumerate(tx.logs):
            print(f"  {c(f'[{i}]', 'dim')} {c(log.address, 'blue')}")
            if log.event_signature:
                print(f"      {c('Event:', 'cyan')} {c(log.event_signature, 'green')}")
            else:
                print(f"      {c('Event:', 'cyan')} {c('(unknown)', 'yellow')}")
            
            # Show topics
            for j, topic in enumerate(log.topics):
                label = "Topic0 (sig):" if j == 0 else f"Topic{j}:"
                print(f"      {c(label, 'dim')} {topic[:42]}...")
            
            # Show data if present
            if log.data and log.data != "0x":
                if len(log.data) > 66:
                    print(f"      {c('Data:', 'dim')} {log.data[:66]}...")
                else:
                    print(f"      {c('Data:', 'dim')} {log.data}")
            print()
    
    # Internal calls
    if tx.internal_calls:
        print(c("─" * 70, "dim"))
        print(c(f"  INTERNAL CALLS ({len(tx.internal_calls)} traces)", "bold"))
        print(c("─" * 70, "dim"))
        print()
        
        for i, call in enumerate(tx.internal_calls):
            type_color = "red" if call.error else "magenta"
            print(f"  {c(f'[{i}]', 'dim')} {c(call.type, type_color)}")
            print(f"      {c('From:', 'cyan')} {call.from_addr}")
            print(f"      {c('To:', 'cyan')}   {call.to_addr}")
            
            value_eth = wei_to_eth(call.value)
            if value_eth != "0":
                print(f"      {c('Value:', 'cyan')} {value_eth} ETH")
            
            if call.decoded and call.decoded.signature:
                print(f"      {c('Fn:', 'cyan')}    {c(call.decoded.signature, 'green')}")
            elif call.decoded and call.decoded.selector:
                print(f"      {c('Sel:', 'cyan')}   {call.decoded.selector}")
            
            if call.error:
                print(f"      {c('Error:', 'red')} {call.error}")
            print()
    
    print(c("═" * 70, "dim"))
    print()


def to_dict(obj) -> dict:
    """Convert dataclass to dict, handling nested dataclasses."""
    if hasattr(obj, "__dataclass_fields__"):
        result = {}
        for field in obj.__dataclass_fields__:
            value = getattr(obj, field)
            result[field] = to_dict(value)
        return result
    elif isinstance(obj, list):
        return [to_dict(item) for item in obj]
    else:
        return obj


def cmd_decode(args):
    """Decode a transaction."""
    tx_hash = args.tx_hash
    
    # Validate tx hash format
    if not tx_hash.startswith("0x"):
        tx_hash = "0x" + tx_hash
    if len(tx_hash) != 66:
        print(f"Error: Invalid transaction hash: {tx_hash}", file=sys.stderr)
        sys.exit(1)
    
    try:
        decoded = decode_transaction(
            tx_hash,
            chain=args.chain,
            include_trace=args.trace,
        )
        
        if args.json:
            print(json.dumps(to_dict(decoded), indent=2))
        else:
            print_transaction(decoded)
    
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


def cmd_selector(args):
    """Look up a function selector."""
    selector = args.selector
    if not selector.startswith("0x"):
        selector = "0x" + selector
    
    signatures = lookup_selector(selector)
    
    if signatures:
        print(f"Selector: {selector}")
        print(f"Matches:")
        for sig in signatures:
            print(f"  - {sig}")
    else:
        print(f"Selector: {selector}")
        print(f"No matches found")


def cmd_event(args):
    """Look up an event topic."""
    topic = args.topic
    if not topic.startswith("0x"):
        topic = "0x" + topic
    
    signatures = lookup_event_topic(topic)
    
    if signatures:
        print(f"Topic: {topic}")
        print(f"Matches:")
        for sig in signatures:
            print(f"  - {sig}")
    else:
        print(f"Topic: {topic}")
        print(f"No matches found")


def cmd_chains(args):
    """List supported chains."""
    print("Supported chains:")
    for key, config in CHAINS.items():
        print(f"  {key:12} - {config['name']} (chain ID: {config['chain_id']})")


def main():
    # Check if first arg looks like a tx hash - handle it directly
    if len(sys.argv) > 1 and sys.argv[1].startswith("0x") and len(sys.argv[1]) == 66:
        # Direct tx hash mode
        parser = argparse.ArgumentParser(description="Decode a transaction")
        parser.add_argument("tx_hash", help="Transaction hash")
        parser.add_argument("--chain", "-c", default="eth", help="Chain")
        parser.add_argument("--json", "-j", action="store_true", help="JSON output")
        parser.add_argument("--trace", "-t", action="store_true", help="Include traces")
        args = parser.parse_args()
        cmd_decode(args)
        return
    
    parser = argparse.ArgumentParser(
        description="EVM Transaction Decoder",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  txdecode 0xabc123...                    # Decode tx on mainnet
  txdecode 0xabc123... --chain polygon    # Decode on Polygon
  txdecode 0xabc123... --json             # Output as JSON
  txdecode selector 0xa9059cbb            # Look up selector
  txdecode event 0xddf2...                # Look up event topic
  txdecode chains                         # List supported chains
        """
    )
    
    subparsers = parser.add_subparsers(dest="command", required=True)
    
    # Selector lookup
    p_sel = subparsers.add_parser("selector", help="Look up function selector")
    p_sel.add_argument("selector", help="4-byte selector (hex)")
    p_sel.set_defaults(func=cmd_selector)
    
    # Event lookup
    p_evt = subparsers.add_parser("event", help="Look up event topic")
    p_evt.add_argument("topic", help="Event topic hash")
    p_evt.set_defaults(func=cmd_event)
    
    # Chains list
    p_chains = subparsers.add_parser("chains", help="List supported chains")
    p_chains.set_defaults(func=cmd_chains)
    
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
