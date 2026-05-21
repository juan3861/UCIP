"""
UCIP v1 — Basic Usage Example
===============================
Demonstrates all core features:
  - Compress user instructions (L1, L2, L3)
  - Decompress responses
  - Benchmark savings
  - Generate UCIP system prompt
  - Compress tool definitions
  - Graceful degradation for short messages

Run: python examples/basic_usage.py
"""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from ucip import (
    compress_l1, compress_l2, compress_l3,
    decompress_l1, decompress_l2,
    benchmark, estimate_tokens,
    generate_ucip_prompt, build_dict_header,
    compress_tool_def, compress_conversation, decompress_conversation,
    run_tests
)

def separator(title):
    print(f"\n{'─'*60}")
    print(f"  {title}")
    print(f"{'─'*60}")

separator("1. UCIP L1 — Compress User Instruction")

natural = "Read the authentication module at /src/auth/login.py and find all security vulnerabilities. Focus on SQL injection and XSS."
compressed = compress_l1('USR', act='ANALYZE', tgt='/src/auth/login.py', focus='security', ct='sql_injection,xss')

stats = benchmark(natural, compressed)
print(f"  Natural:   {natural}")
print(f"  UCIP L1:   {compressed}")
print(f"  Tokens:    {stats['original_tokens_est']} → {stats['compressed_tokens_est']}")
print(f"  Savings:   {stats['savings_percent']}%")

separator("2. UCIP L1 — Decompress Response")

response_ucip = "ASR|act=ANALYZE|focus=auth|depth=3|ct=Found SQL injection at line 42 and XSS at line 89"
parsed = decompress_l1(response_ucip)
print(f"  UCIP:      {response_ucip}")
print(f"  Parsed:    type={parsed['type']}, act={parsed.get('act')}, focus={parsed.get('focus')}")

separator("3. UCIP L1/L2/L3 — Compression Levels")

instruction = "Read the file at /home/project/main.py and analyze for performance issues"
l1 = compress_l1('USR', act='READ', tgt='/home/project/main.py', focus='performance')
l2 = compress_l2('USR', act='READ', tgt='/home/project/main.py', fl='+deep')
l3 = compress_l3('USR', act='READ', tgt='/home/project/main.py')

print(f"  Natural:    {instruction}  ({estimate_tokens(instruction)} tok)")
print(f"  L1 (pipe):  {l1}  ({estimate_tokens(l1)} tok)")
print(f"  L2 (dict):  {l2}  ({estimate_tokens(l2)} tok)")
print(f"  L3 (symb):  {l3}  ({estimate_tokens(l3)} tok)")

separator("4. System Prompt + Tool Definitions")

prompt = generate_ucip_prompt(
    agent_name='my-agent',
    tools=['read_file', 'web_search', 'terminal', 'write_file'],
    mode='agentic',
    level=1
)
tool_def = compress_tool_def('read_file', {'path': 'str', 'encoding': 'str'})
print(f"  System prompt: {estimate_tokens(prompt)} tok")
print(f"  Tool definition: {tool_def}")

separator("5. Batch Conversation Compression")

messages = [
    {'role': 'user', 'content': 'Read /src/main.py and find performance issues'},
    {'role': 'assistant', 'content': 'Found 3 hotspots: memory leak at line 45, N+1 query at line 67, blocking IO at line 120'},
    {'role': 'user', 'content': 'Fix the N+1 query first'},
]
compressed = compress_conversation(messages, level=1)
print(f"  Original: {sum(estimate_tokens(m['content']) for m in messages)} tok")
print(f"  UCIP L1:  {sum(estimate_tokens(c) for c in compressed)} tok")

separator("6. Graceful Degradation")

short = compress_l1('USR', ct='hello')
print(f"  Short msg:   'hello' → '{short}' (passes through — no overhead)")

separator("7. Dictionary Header (L2)")

dict_h = build_dict_header()
print(f"  Dict header: {dict_h[:100]}...")
print(f"  Tokens: {estimate_tokens(dict_h)} (sent once per session)")

print(f"\n{'═'*60}")
print("  UCIP v1 — All features demonstrated. Ready for production.")
print(f"  Any LLM. Any agent. Zero dependencies. {stats['savings_percent']}% savings.")
print(f"{'═'*60}")
