"""
Psi-TETO v2 — Demo Example
============================
Demonstrates the Psi-TETO engine (layered on UCIP):
  - Session registration
  - Message compression
  - Tool result minimization
  - Predictive cache
  - Stats tracking

Run: python examples/psiteto_demo.py
"""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from psiteto_v2 import PsiTetoV2
from ucip import estimate_tokens

def separator(title):
    print(f"\n{'─'*55}")
    print(f"  {title}")
    print(f"{'─'*55}")

# Initialize engine
engine = PsiTetoV2(level=2)
engine.register('code-reviewer', ['read_file', 'web_search', 'terminal', 'write_file'])

separator("1. Session Registration")

sys_prompt = engine.make_system_prompt(
    agent_name='code-reviewer',
    tools=['read_file', 'web_search', 'terminal'],
    extra='You are a code security auditor. Focus on critical vulnerabilities.'
)
print(f"  System prompt: {estimate_tokens(sys_prompt)} tok")
print(f"  First line:    {sys_prompt.split(chr(10))[6]}...")

separator("2. Compress User Messages (multi-turn)")

turns = [
    "Review the auth module at /src/auth/login.py for SQL injection and XSS vulnerabilities",
    "Focus on the password reset race condition at line 78",
    "Implement the fix using database transactions",
    "Show me the test results",
    "Deploy to production",
]

print(f"  {'Turn':<6} {'Original':<10} {'PSI':<10} {'Savings':<10}")
print(f"  {''.join(['─']*36)}")
for i, text in enumerate(turns):
    result = engine.compress(text)
    sav = result['savings_pct']
    print(f"  T{i+1:<5} {result['original_tokens']:<10} {result['tokens']:<10} {sav}%")

separator("3. Cache Demonstration")

engine.compress("What are the most common SQL injection patterns?")
result_cached = engine.compress("What are the most common SQL injection patterns?")
print(f"  First query:  processed normally")
print(f"  Same query:   from_cache={result_cached.get('from_cache')}, tokens={result_cached['tokens']}")

separator("4. Tool Result Minimization")

# Simulate a long file read
tool_output = """LINE 1-245:/src/auth/login.py
import os, bcrypt, jwt, flask
from flask import request, session

SECRET_KEY = 'dev-secret-123'

@app.route('/login', methods=['POST'])
def login():
    username = request.form['username']
    password = request.form['password']
    query = f"SELECT * FROM users WHERE username='{username}' AND password='{password}'"
    result = db.execute(query)
    if result:
        token = jwt.encode({'user': username}, SECRET_KEY, algorithm='HS256')
        return jsonify({'token': token})
    return jsonify({'error': 'Invalid credentials'}), 401

@app.route('/reset-password', methods=['POST'])
def reset_password():
    token = request.form['token']
    new_password = request.form['password']
    try:
        data = jwt.decode(token, SECRET_KEY, algorithms=['HS256'])
        user_id = data['user']
        temp_token = generate_temp_token()
        if validate_token(temp_token):
            db.execute(f"UPDATE users SET password='{new_password}' WHERE id={user_id}")
            db.execute(f"DELETE FROM temp_tokens WHERE token='{temp_token}'")
            return jsonify({'status': 'password_reset'})
        return jsonify({'error': 'invalid_token'})
    except Exception:
        return jsonify({'error': 'invalid_token'}), 401"""

minimized = engine.minimize_tool_result(tool_output, 'file')
print(f"  Original:  {estimate_tokens(tool_output)} tok")
print(f"  Minimized: {estimate_tokens(minimized)} tok")
print(f"  Savings:   {round((1 - estimate_tokens(minimized)/max(estimate_tokens(tool_output),1))*100, 1)}%")
print(f"  Preview:   {minimized[:100]}...")

separator("5. Learn Patterns + Prediction")

engine.learn_pattern("Show me the auth module", "Now fix the SQL injection")
engine.learn_pattern("Show me the code", "Now explain what it does")
print("  Learned patterns:")
print("    'Show me the auth module' → 'Now fix the SQL injection'")
print("    'Show me the code' → 'Now explain what it does'")

separator("6. Engine Statistics")

stats = engine.get_stats()
print(f"  Engine:           {stats['engine']}")
print(f"  Original tokens:  {stats['original_tokens']}")
print(f"  Compressed:       {stats['compressed_tokens']}")
print(f"  Savings:          {stats['savings_pct']}%")
print(f"  Cache hits:       {stats['cache_hit_rate']}%")
print(f"  Tokenizer rate:   {stats['tokenizer_rate']}%")
print(f"  Minimizer dedup:  {stats['minimizer_dedup']}")

print(f"\n{'═'*55}")
print("  Psi-TETO v2 on UCIP v1 — Ready for production.")
print(f"  Total savings: {stats['savings_pct']}% vs traditional communication.")
print(f"{'═'*55}")
