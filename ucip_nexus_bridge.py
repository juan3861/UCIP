"""
UCIP Nexus Bridge — Pipeline de compressão universal para Nexus Server
=====================================================================
Intercepta mensagens no formato OpenAI/Anthropic, comprime com UCIP,
envia ao LLM, e descomprime a resposta.

Funciona com qualquer LLM (DeepSeek, GPT, Claude, etc.)
e qualquer formato de API (OpenAI, Anthropic, custom).

Integração: drop-in no rotator.py ou como camada de middleware.
"""

import sys
import os
import json
import time
import logging
from typing import Optional, Dict, List, Any

# UCIP core
sys.path.insert(0, os.path.abspath(
    r'F:\AetherMind_Apotheosis_Final\aethermind_core\ucip'))
from ucip import (
    compress, decompress, decompress_l1, compress_l1,
    build_dict_header, generate_ucip_prompt,
    benchmark, estimate_tokens,
    UCIP_TYPES, DEFAULT_TOOL_DICT
)

logger = logging.getLogger('ucip_bridge')


class UCIPBridge:
    """
    UCIP Bridge — Comprime mensagens ANTES do LLM, descomprime DEPOIS.
    
    Uso:
        bridge = UCIPBridge(level=2, agent_name='hermes')
        compressed_msgs = bridge.compress_conversation(messages)
        # ... send compressed_msgs to LLM ...
        decompressed = bridge.decompress_response(llm_response)
    """
    
    def __init__(self, level: int = 1, agent_name: str = 'agent',
                 auto_detect: bool = True, tools: List[str] = None,
                 stats_log: bool = True):
        """
        Args:
            level: UCIP compression level (1=universal, 2=dictionary, 3=symbolic)
            agent_name: Nome do agente para system prompt
            auto_detect: Auto-detectar nível baseado no LLM alvo
            tools: Lista de ferramentas disponíveis
            stats_log: Logar estatísticas de compressão
        """
        self.level = level
        self.agent_name = agent_name
        self.auto_detect = auto_detect
        self.tools = tools or []
        self.stats_log = stats_log
        self.stats = {
            'total_messages': 0,
            'total_original_tokens': 0,
            'total_compressed_tokens': 0,
            'total_time_saved_ms': 0,
        }
        
        # Detectar nível automaticamente por modelo
        self.model_levels = {
            # Modelos que entendem UCIP nativamente
            'deepseek': 2,
            'gpt-4': 2,
            'gpt-4o': 2,
            'claude': 2,
            'gemini': 2,
            # Modelos menores/menos capazes
            'gpt-3.5': 1,
            'llama': 1,
            'mistral': 1,
            'phi': 1,
        }
    
    def set_model(self, model_name: str):
        """Auto-ajusta nível baseado no modelo LLM."""
        if not self.auto_detect:
            return
        model_lower = model_name.lower()
        for key, lvl in self.model_levels.items():
            if key in model_lower:
                self.level = lvl
                logger.info(f"UCIP level set to L{lvl} for model {model_name}")
                return
        logger.info(f"Model {model_name} unknown, using L{self.level}")
    
    def compress_conversation(self, messages: List[Dict],
                               system_prompt: Optional[str] = None,
                               tools_defs: Optional[List[Dict]] = None,
                               inject_ucip_prompt: bool = True) -> Dict:
        """
        Comprime uma conversa inteira.
        
        Args:
            messages: Lista de mensagens no formato OpenAI
            system_prompt: System prompt original
            tools_defs: Definições de ferramentas
            inject_ucip_prompt: Injetar definição UCIP no system prompt
        
        Returns:
            Dict com messages comprimidas, sistema, e estatísticas
        """
        start = time.time()
        
        # 1. Processar system prompt
        ucip_system = None
        if system_prompt:
            if inject_ucip_prompt:
                # Injetar definição UCIP + manter prompt original compactado
                ucip_system = generate_ucip_prompt(
                    agent_name=self.agent_name,
                    tools=self.tools or [],
                    mode='agentic',
                    level=self.level,
                    extra_instructions=system_prompt
                )
            else:
                # Comprimir system prompt existente
                ucip_system = f"SYS|ct={system_prompt[:200]}|sum={system_prompt[:50]}..."
        
        # 2. Enriquecer system prompt com instruções UCIP
        if ucip_system and self.level >= 2:
            dict_hdr = build_dict_header()
            ucip_system += f"\n\n{self._ucip_instructions()}"
        
        # 3. Comprimir cada mensagem
        compressed_msgs = []
        original_total = 0
        compressed_total = 0
        
        for msg in messages:
            role = msg.get('role', '')
            content = msg.get('content', '')
            
            if not content:
                compressed_msgs.append(msg)
                continue
            
            # Comprimir baseado no role
            if role == 'user' and ucip_system:
                compressed = self._compress_user(content)
            elif role == 'assistant':
                compressed = self._compress_assistant(content)
            elif role == 'tool' or 'tool_call_id' in msg:
                compressed = content  # Tool results pass through
            else:
                compressed = content
            
            original_total += estimate_tokens(content)
            compressed_total += estimate_tokens(compressed)
            
            new_msg = dict(msg)
            new_msg['content'] = compressed
            compressed_msgs.append(new_msg)
        
        elapsed = (time.time() - start) * 1000
        
        # Stats
        if self.stats_log:
            self.stats['total_messages'] += len(messages)
            self.stats['total_original_tokens'] += original_total
            self.stats['total_compressed_tokens'] += compressed_total
            savings = ((original_total - compressed_total) / max(original_total, 1)) * 100
            logger.info(
                f"Compressed {len(messages)} msgs: "
                f"{original_total}→{compressed_total} tok "
                f"({savings:.1f}% saved) in {elapsed:.0f}ms"
            )
        
        result = {
            'messages': compressed_msgs,
            'system': ucip_system if inject_ucip_prompt else system_prompt,
            'stats': {
                'original_tokens': original_total,
                'compressed_tokens': compressed_total,
                'savings_percent': round(
                    ((original_total - compressed_total) / max(original_total, 1)) * 100, 1
                ),
                'compression_time_ms': round(elapsed, 1),
            }
        }
        
        # Tool definitions — compressados
        if tools_defs:
            result['tools'] = self._compress_tools(tools_defs)
        
        return result
    
    def decompress_response(self, response_text: str) -> str:
        """
        Descomprime resposta do LLM de volta para formato legível.
        Se não for UCIP, retorna como está (graceful degradation).
        """
        if not response_text:
            return response_text
        
        # Tenta detectar se resposta está em UCIP
        parsed = decompress(response_text)
        
        if parsed['type'] in UCIP_TYPES:
            # Extrair conteúdo comprimido
            if parsed.get('ct'):
                return parsed['ct']
            elif parsed.get('content'):
                return parsed['content']
            elif parsed.get('act'):
                return f"Action: {parsed['act']} | {parsed.get('ct', '')}"
            else:
                return str(parsed)
        
        # Não é UCIP — retornar como está
        return response_text
    
    def _compress_user(self, content: str) -> str:
        """Comprime mensagem de usuário."""
        # Tenta detectar instrução com contexto
        is_analysis = any(w in content.lower() for w in 
                         ['analyze', 'find', 'check', 'review', 'debug'])
        is_read = any(w in content.lower() for w in
                     ['read', 'open', 'show me', 'display'])
        is_write = any(w in content.lower() for w in
                      ['write', 'create', 'make', 'generate'])
        
        if is_analysis:
            return compress('USR', level=self.level,
                           act='A', ct=content[:150])
        elif is_read:
            return compress('USR', level=self.level,
                           act='R', ct=content[:150])
        elif is_write:
            return compress('USR', level=self.level,
                           act='W', ct=content[:150])
        else:
            return compress('USR', level=self.level,
                           act='Q', ct=content[:200])
    
    def _compress_assistant(self, content: str) -> str:
        """Comprime resposta do assistente."""
        # Se já tem formato de tool call, não comprimir
        if '<tool' in content.lower() or '"tool_calls"' in content.lower():
            return content
        
        # Comprimir resposta normal
        if len(content) > 100:
            return compress('ASR', level=self.level, ct=content)
        
        return content
    
    def _compress_tools(self, tools_defs: List[Dict]) -> List:
        """Comprime definições de ferramentas para mínimo de tokens."""
        compressed = []
        from ucip import compress_tool_def
        
        for tool in tools_defs:
            if isinstance(tool, dict):
                name = tool.get('function', tool).get('name', 'unknown')
                params = tool.get('function', tool).get('parameters', {}).get('properties', {})
                param_types = {k: v.get('type', 'str') for k, v in params.items()}
                compressed.append(compress_tool_def(name, param_types))
        
        return compressed if compressed else tools_defs
    
    def _ucip_instructions(self) -> str:
        """Instruções UCIP para o system prompt."""
        return """
UCIP COMPRESSION RULES:
  1. Messages use UCIP format: [TYPE]|[KEY]=[VALUE]
  2. User input starts with: USR|act=VERB|ct=content
  3. Your response starts with: ASR|act=VERB|ct=content  
  4. Tool calls: TOOL|name=code|param=value
  5. Use +flags: +quick (brief), +deep (thorough), +raw (unformatted)
  
  Examples:
    User: USR|act=R|tgt=/file.py|fl=+deep
    You: ASR|act=A|focus=bugs|ct=Found 3 issues in auth
"""

    def get_stats(self) -> Dict:
        """Retorna estatísticas acumuladas."""
        total_savings = 0
        if self.stats['total_original_tokens'] > 0:
            total_savings = (
                (self.stats['total_original_tokens'] - self.stats['total_compressed_tokens'])
                / self.stats['total_original_tokens'] * 100
            )
        return {
            **self.stats,
            'avg_savings_percent': round(total_savings, 1),
            'level': self.level,
            'agent': self.agent_name,
        }


# =============================================================================
# CLI — Testar UCIP Bridge diretamente
# =============================================================================

def demo():
    """Demonstração interativa do UCIP Bridge."""
    print("═══ UCIP v1 — Nexus Bridge Demo ═══\n")
    
    bridge = UCIPBridge(level=2, agent_name='hermes-demo',
                        tools=['read_file', 'web_search', 'terminal',
                               'write_file', 'search_files', 'patch'])
    
    # Exemplo 1: Compressão de conversa
    print("--- Conversa Original ---")
    messages = [
        {'role': 'system', 'content': 'You are a code analysis assistant.'},
        {'role': 'user', 'content': 'Read the authentication module and find security vulnerabilities. Check for SQL injection, XSS, and auth bypass patterns.'},
        {'role': 'assistant', 'content': 'I will analyze the authentication module for security issues.'},
    ]
    
    for m in messages:
        tok = estimate_tokens(m['content'])
        print(f"  {m['role']}: {m['content'][:60]}... ({tok} tok)")
    
    result = bridge.compress_conversation(messages, system_prompt=messages[0]['content'])
    
    print("\n--- Conversa Comprimida (UCIP L2) ---")
    for msg in result['messages']:
        tok = estimate_tokens(msg['content'])
        print(f"  {msg['role']}: {msg['content'][:60]}... ({tok} tok)")
    
    print(f"\n--- Resultado ---")
    s = result['stats']
    print(f"  Tokens: {s['original_tokens']} → {s['compressed_tokens']}")
    print(f"  Economia: {s['savings_percent']}%")
    print(f"  Tempo compressão: {s['compression_time_ms']}ms")
    
    # Exemplo 2: Decompressão de resposta
    print("\n--- Decompressão de Resposta UCIP ---")
    ucip_response = "ASR|act=ANALYZE|focus=security|depth=3|ct=Found 2 SQL injection points in auth.py lines 45-60. One XSS in login template line 89."
    decompressed = bridge.decompress_response(ucip_response)
    print(f"  UCIP:    {ucip_response}")
    print(f"  Natural: {decompressed}")
    
    # Stats acumuladas
    print(f"\n--- Estatísticas Acumuladas ---")
    all_stats = bridge.get_stats()
    print(f"  Total mensagens: {all_stats['total_messages']}")
    print(f"  Economia média: {all_stats['avg_savings_percent']}%")
    print(f"  Nível UCIP: L{all_stats['level']}")


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    demo()
