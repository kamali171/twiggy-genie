import React, { useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  Globe,
  Loader2,
  Mic,
  MicOff,
  Minus,
  Plus,
  Send,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Trash2,
  User,
  Volume2,
  VolumeX,
  Wrench,
} from 'lucide-react';
import { agentApi, cartApi } from '../api/client';
import DishCard from '../components/DishCard';

const VOICE_LANGUAGES = [
  { code: 'en-IN', label: 'English (IN)' },
  { code: 'ta-IN', label: 'தமிழ் (Tamil)' },
  { code: 'ta-Latn', label: 'Tanglish' },
  { code: 'hi-IN', label: 'हिन्दी (Hindi)' },
  { code: 'hi-Latn', label: 'Hinglish' },
  { code: 'te-IN', label: 'తెలుగు (Telugu)' },
  { code: 'kn-IN', label: 'ಕನ್ನಡ (Kannada)' },
  { code: 'ml-IN', label: 'മലയാളം (Malayalam)' },
  { code: 'mr-IN', label: 'मराठी (Marathi)' },
  { code: 'bn-IN', label: 'বাংলা (Bengali)' },
];

const QUICK_PROMPTS = [
  'I want something spicy under ₹300 without peanuts',
  'Enakku spicy ah irukura veg food venum, 300 kulla',
  'Enakku oru paneer dosa order pannu',
  'Suggest something different',
  'Make it two',
  'Mujhe 300 rupaye ke andar vegetarian food chahiye',
  'Order my usual',
  'Preview my order',
];

function renderBoldText(text) {
  return (text || '').split('\n').map((line, i) => {
    const parts = line.split(/(\*\*.*?\*\*|`.*?`|\*.*?\*)/g);
    return (
      <p key={i} className={i > 0 ? 'mt-1.5' : ''}>
        {parts.map((part, idx) => {
          if (part.startsWith('**') && part.endsWith('**')) {
            return <strong key={idx} className="font-semibold">{part.slice(2, -2)}</strong>;
          }
          if (part.startsWith('`') && part.endsWith('`')) {
            return (
              <code key={idx} className="rounded bg-forest-900/10 px-1.5 py-0.5 text-[11px] font-mono">
                {part.slice(1, -1)}
              </code>
            );
          }
          if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
            return <em key={idx} className="italic opacity-90">{part.slice(1, -1)}</em>;
          }
          return <span key={idx}>{part}</span>;
        })}
      </p>
    );
  });
}

function makeGreeting(user) {
  const firstName = user?.name?.split(' ')[0] || 'there';
  const allergens = user?.allergens?.length ? ` and avoid **${user.allergens.join(', ')}**` : '';
  return `Hi ${firstName}! I'm **Twiggy Genie**, your AI food companion. I remember your **${
    user?.diet || 'veg'
  }** preference${allergens}. Speak or type in **English, Tamil, Tanglish, Hindi, or Hinglish** — what are you craving in **${
    user?.city || 'Bengaluru'
  }** today?`;
}

export default function ChatView({
  initialPrompt,
  onClearInitialPrompt,
  user,
  cart,
  onAddToCart,
  onRefreshCart,
  onOpenMenu,
  onGoToOrders,
}) {
  const [sessionId, setSessionId] = useState(null);
  const [language, setLanguage] = useState('en-IN');
  const [voiceReply, setVoiceReply] = useState(false);
  const [listening, setListening] = useState(false);
  const [voiceNote, setVoiceNote] = useState('');
  const [liveTrace, setLiveTrace] = useState([]);
  const [messages, setMessages] = useState([
    {
      role: 'assistant',
      isGreeting: true,
      text: makeGreeting(user),
      safetyFlags: [],
      toolCalls: [],
    },
  ]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [highValAck, setHighValAck] = useState(false);
  const endRef = useRef(null);
  const sentInitialPromptRef = useRef(null);
  const recognitionRef = useRef(null);

  useEffect(() => {
    setMessages((prev) =>
      prev.map((m, idx) => (idx === 0 && m.isGreeting ? { ...m, text: makeGreeting(user) } : m))
    );
  }, [user?.name, user?.diet, user?.city, user?.allergens?.join(',')]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, loading, liveTrace]);

  const speakText = (rawText, langOverride) => {
    if (!voiceReply || typeof window === 'undefined' || !('speechSynthesis' in window)) return;
    try {
      window.speechSynthesis.cancel();
      const plain = (rawText || '').replace(/[*`_#]/g, '').replace(/₹/g, 'rupees ');
      const utter = new SpeechSynthesisUtterance(plain.slice(0, 450));
      const target = langOverride || language;
      utter.lang = target === 'ta-Latn' ? 'en-IN' : target === 'hi-Latn' ? 'hi-IN' : target;
      utter.rate = 1.0;
      window.speechSynthesis.speak(utter);
    } catch {
      /* ignore TTS errors */
    }
  };

  const sendMessage = async (text, extra = {}) => {
    const trimmed = (text || '').trim();
    if (!trimmed || loading) return;
    if (!extra.confirm_order) {
      setMessages((prev) => [...prev, { role: 'user', text: trimmed }]);
    }
    setInput('');
    setVoiceNote('');
    setLiveTrace([]);
    setLoading(true);

    const streamMsgId = `stream_${Date.now()}`;
    setMessages((prev) => [
      ...prev,
      { role: 'assistant', id: streamMsgId, text: '', streaming: true, toolCalls: [], safetyFlags: [] },
    ]);

    try {
      const token = localStorage.getItem('twiggy_user_token');
      const headers = { 'Content-Type': 'application/json' };
      if (token) headers['X-User-Token'] = token;

      const resp = await fetch('/api/agent/chat/stream', {
        method: 'POST',
        headers,
        body: JSON.stringify({
          message: trimmed,
          session_id: sessionId,
          language,
          ...extra,
        }),
      });

      if (!resp.ok || !resp.body) {
        const errJson = await resp.json().catch(() => ({}));
        throw new Error(errJson.detail || `HTTP ${resp.status}`);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let streamedText = '';

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split('\n\n');
        buffer = events.pop() || '';

        for (const rawEv of events) {
          const line = rawEv.trim();
          if (!line.startsWith('data:')) continue;
          const ev = JSON.parse(line.slice(5).trim());

          if (ev.type === 'status') {
            setLiveTrace((t) => [...t, `Detected: ${ev.intent || ev.stage}${ev.detected_language ? ` (${ev.detected_language})` : ''}`]);
          } else if (ev.type === 'tool_start') {
            setLiveTrace((t) => [...t, `Running MCP: ${ev.tool}…`]);
          } else if (ev.type === 'tool_done') {
            setLiveTrace((t) => [...t, `${ev.tool}: ${ev.ok ? 'done' : 'blocked'}`]);
          } else if (ev.type === 'token') {
            streamedText += ev.text;
            setMessages((prev) =>
              prev.map((m) => (m.id === streamMsgId ? { ...m, text: streamedText } : m))
            );
          } else if (ev.type === 'final') {
            const res = ev.data;
            setSessionId(res.session_id);
            setMessages((prev) =>
              prev.map((m) =>
                m.id === streamMsgId
                  ? {
                      role: 'assistant',
                      text: res.reply,
                      intent: res.intent,
                      detectedLanguage: res.detected_language,
                      recommendations: res.recommendations || [],
                      restaurants: res.restaurants || [],
                      cart: res.cart,
                      orderPreview: res.order_preview,
                      order: res.order,
                      safetyFlags: res.safety_flags || [],
                      toolCalls: res.tool_calls || [],
                      requiresConfirmation: res.requires_confirmation,
                      llmMode: res.llm_mode,
                      streaming: false,
                    }
                  : m
              )
            );
            speakText(res.reply, res.detected_language);
            if (res.cart || res.order) {
              onRefreshCart();
            }
            if (res.order) {
              setHighValAck(false);
            }
          } else if (ev.type === 'error') {
            throw new Error(ev.detail || 'Streaming error');
          }
        }
      }
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === streamMsgId
            ? {
                role: 'assistant',
                text: `Sorry, something went wrong reaching AI Genie: ${err.message}. Make sure the FastAPI backend is running on port 8080.`,
                isError: true,
                streaming: false,
              }
            : m
        )
      );
    } finally {
      setLoading(false);
      setLiveTrace([]);
    }
  };

  useEffect(() => {
    if (initialPrompt && sentInitialPromptRef.current !== initialPrompt) {
      sentInitialPromptRef.current = initialPrompt;
      sendMessage(initialPrompt);
      onClearInitialPrompt?.();
    } else if (!initialPrompt) {
      sentInitialPromptRef.current = null;
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialPrompt]);

  const handleClearChat = async () => {
    if (sessionId) {
      try {
        await agentApi.clearHistory(sessionId);
      } catch {
        /* ignore */
      }
    }
    setSessionId(null);
    setMessages([{ role: 'assistant', isGreeting: true, text: makeGreeting(user), safetyFlags: [], toolCalls: [] }]);
  };

  const handleCartInlineMutate = async (payload) => {
    try {
      await cartApi.mutate(payload);
      onRefreshCart();
    } catch {
      /* handled by parent */
    }
  };

  const toggleVoiceInput = () => {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      setVoiceNote('Voice recognition is best supported in Chrome or Edge.');
      return;
    }
    if (listening && recognitionRef.current) {
      recognitionRef.current.stop();
      setListening(false);
      return;
    }
    const rec = new SpeechRecognition();
    rec.lang = language === 'ta-Latn' ? 'en-IN' : language === 'hi-Latn' ? 'en-IN' : language;
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    recognitionRef.current = rec;
    rec.onstart = () => {
      setListening(true);
      setVoiceNote(`Listening (${VOICE_LANGUAGES.find((l) => l.code === language)?.label || language})…`);
    };
    rec.onerror = (e) => {
      setListening(false);
      setVoiceNote(`Voice error: ${e.error}. Try again or type your message.`);
    };
    rec.onend = () => setListening(false);
    rec.onresult = (event) => {
      const transcript = event.results?.[0]?.[0]?.transcript || '';
      if (transcript) {
        setVoiceNote(`Heard: “${transcript}”`);
        sendMessage(transcript);
      }
    };
    rec.start();
  };

  const handleConfirmPreview = (preview) => {
    if (preview.high_value_confirmation_required && !highValAck) return;
    sendMessage('Yes, place the order', {
      confirm_order: true,
      confirmation_token: preview.confirmation_id || preview.confirmation_token,
      high_value_confirmed: preview.high_value_confirmation_required ? highValAck : false,
    });
  };

  return (
    <div className="grid gap-5 lg:grid-cols-12">
      {/* Main Chat Column */}
      <div className="lg:col-span-8 flex flex-col glass-panel rounded-[2rem] overflow-hidden h-[calc(100vh-140px)] min-h-[560px]">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-forest-900/10 bg-forest-900 px-5 py-3 text-cream-50">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-limeaccent-400 text-forest-950">
              <Bot className="h-5 w-5" />
            </div>
            <div>
              <div className="font-display text-base font-bold leading-tight">Twiggy Genie Assistant</div>
              <div className="text-[11px] text-limeaccent-300/90 flex items-center gap-1.5">
                <span className="h-1.5 w-1.5 rounded-full bg-limeaccent-400" />
                Live SSE Stream • Tamil / Tanglish / Hindi / English
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <div className="inline-flex items-center gap-1 rounded-full bg-white/10 px-2.5 py-1 text-[11px]">
              <Globe className="h-3.5 w-3.5 text-limeaccent-300" />
              <select
                value={language}
                onChange={(e) => setLanguage(e.target.value)}
                className="bg-transparent text-cream-50 outline-none text-[11px] font-medium cursor-pointer"
              >
                {VOICE_LANGUAGES.map((l) => (
                  <option key={l.code} value={l.code} className="text-forest-950">
                    {l.label}
                  </option>
                ))}
              </select>
            </div>
            <button
              onClick={() => {
                if (voiceReply) window.speechSynthesis?.cancel();
                setVoiceReply((v) => !v);
              }}
              title={voiceReply ? 'Mute spoken replies' : 'Speak replies aloud'}
              className={`inline-flex h-8 w-8 items-center justify-center rounded-full transition ${
                voiceReply ? 'bg-limeaccent-400 text-forest-950' : 'bg-white/10 text-cream-50 hover:bg-white/20'
              }`}
            >
              {voiceReply ? <Volume2 className="h-4 w-4" /> : <VolumeX className="h-4 w-4" />}
            </button>
            <button
              onClick={handleClearChat}
              title="Clear chat history"
              className="inline-flex h-8 w-8 items-center justify-center rounded-full bg-white/10 text-cream-50 hover:bg-rose-500/80 transition"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        {/* Message Stream */}
        <div className="flex-1 overflow-y-auto p-4 sm:p-5 space-y-4">
          {messages.map((m, idx) => (
            <div key={m.id || idx} className={`flex gap-2.5 ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
              {m.role === 'assistant' && (
                <div className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-forest-800 text-limeaccent-400">
                  <Sparkles className="h-4 w-4" />
                </div>
              )}

              <div className={`max-w-[88%] space-y-2.5 ${m.role === 'user' ? 'items-end' : 'items-start'}`}>
                <div
                  className={`rounded-2xl px-4 py-3 text-sm leading-relaxed shadow-sm ${
                    m.role === 'user'
                      ? 'bg-forest-800 text-cream-50 rounded-tr-sm'
                      : m.isError
                      ? 'bg-rose-50 text-rose-900 border border-rose-200 rounded-tl-sm'
                      : 'bg-white text-forest-950 border border-forest-900/10 rounded-tl-sm'
                  }`}
                >
                  {m.text ? renderBoldText(m.text) : (
                    <span className="inline-flex items-center gap-1.5 text-xs text-forest-700">
                      <Loader2 className="h-3.5 w-3.5 animate-spin" /> Working…
                    </span>
                  )}
                </div>

                {/* Live / Completed Tool Call & Safety Trace */}
                {(m.safetyFlags?.length > 0 || m.toolCalls?.length > 0 || m.llmMode || m.detectedLanguage) && (
                  <div className="flex flex-wrap gap-1.5">
                    {m.detectedLanguage && m.detectedLanguage !== 'en-IN' && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-indigo-100 px-2.5 py-0.5 text-[10px] font-semibold text-indigo-900">
                        <Globe className="h-2.5 w-2.5" /> {m.detectedLanguage}
                      </span>
                    )}
                    {m.llmMode && (
                      <span
                        className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[10px] font-semibold ${
                          m.llmMode.startsWith('groq:')
                            ? 'bg-limeaccent-400/35 text-forest-950'
                            : 'bg-cream-200 text-forest-800'
                        }`}
                      >
                        <Sparkles className="h-2.5 w-2.5" /> {m.llmMode}
                      </span>
                    )}
                    {m.toolCalls?.map((tc, tIdx) => (
                      <span
                        key={tIdx}
                        className="inline-flex items-center gap-1 rounded-full bg-forest-800/10 px-2.5 py-0.5 text-[10px] font-semibold text-forest-800"
                      >
                        <Wrench className="h-2.5 w-2.5" /> MCP: {tc.tool}
                      </span>
                    ))}
                    {m.safetyFlags?.includes('prompt_injection_neutralized') && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-0.5 text-[10px] font-semibold text-emerald-900">
                        <ShieldCheck className="h-3 w-3" /> Injection Neutralized
                      </span>
                    )}
                    {m.safetyFlags?.includes('allergen_conflict_detected') && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 text-[10px] font-semibold text-amber-900">
                        <AlertTriangle className="h-3 w-3" /> Allergen Guard
                      </span>
                    )}
                    {m.safetyFlags?.includes('high_value_confirmation_required') && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2.5 py-0.5 text-[10px] font-semibold text-rose-900">
                        <AlertTriangle className="h-3 w-3" /> High-Value &gt; ₹2,000 Gate
                      </span>
                    )}
                  </div>
                )}

                {m.restaurants?.length > 0 && (
                  <div className="grid gap-2.5 sm:grid-cols-2">
                    {m.restaurants.slice(0, 4).map((r) => (
                      <button
                        key={r.id}
                        onClick={() => onOpenMenu(r.id)}
                        className="rounded-2xl border border-forest-900/10 bg-white/95 p-3 text-left shadow-card transition hover:border-forest-800/30 hover:shadow-lift"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-sm text-forest-950 truncate">{r.name}</span>
                          <span className="text-[11px] font-bold text-emerald-700">★ {r.rating}</span>
                        </div>
                        <div className="mt-1 text-xs text-forest-800/70">
                          {r.cuisine} • {r.city} • {r.is_open ? `~${r.eta_minutes} min` : 'Closed'}
                        </div>
                      </button>
                    ))}
                  </div>
                )}

                {m.recommendations?.length > 0 && (
                  <div className="grid gap-2.5 sm:grid-cols-2">
                    {m.recommendations.slice(0, 4).map((d) => (
                      <DishCard key={d.id} dish={d} onAddToCart={onAddToCart} compact />
                    ))}
                  </div>
                )}

                {m.orderPreview && (
                  <div className="rounded-2xl border-2 border-forest-800/25 bg-cream-50 p-4 space-y-3 shadow-card">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-display font-bold text-forest-950">
                        Confirm Order • {m.orderPreview.restaurant_name}
                      </span>
                      <span className="rounded-full bg-limeaccent-400/35 px-2.5 py-0.5 text-xs font-bold text-forest-950">
                        ₹{m.orderPreview.total_amount.toFixed(2)}
                      </span>
                    </div>
                    <div className="text-[11px] text-forest-800/80">
                      Customer: <strong>{m.orderPreview.customer_name || user?.name}</strong> • ID:{' '}
                      <code className="font-mono">{m.orderPreview.confirmation_id || m.orderPreview.confirmation_token}</code>
                    </div>
                    <div className="text-xs text-forest-800/80 space-y-1">
                      {m.orderPreview.items.map((it) => (
                        <div key={it.dish_id} className="flex justify-between">
                          <span>{it.quantity}× {it.dish_name}</span>
                          <span className="font-semibold">₹{it.line_total.toFixed(2)}</span>
                        </div>
                      ))}
                      <div className="border-t border-forest-900/10 pt-1.5 flex justify-between">
                        <span>GST + Delivery</span>
                        <span>₹{(m.orderPreview.tax_amount + m.orderPreview.delivery_fee).toFixed(2)}</span>
                      </div>
                    </div>
                    {m.orderPreview.high_value_confirmation_required && (
                      <label className="flex items-start gap-2 rounded-xl bg-rose-50 p-2.5 text-xs text-rose-900">
                        <input
                          type="checkbox"
                          checked={highValAck}
                          onChange={(e) => setHighValAck(e.target.checked)}
                          className="mt-0.5"
                        />
                        <span>
                          I explicitly confirm placing this high-value order exceeding ₹{m.orderPreview.high_value_threshold}.
                        </span>
                      </label>
                    )}
                    <button
                      onClick={() => handleConfirmPreview(m.orderPreview)}
                      disabled={loading || (m.orderPreview.high_value_confirmation_required && !highValAck)}
                      className="btn-primary w-full"
                    >
                      <CheckCircle2 className="h-4 w-4" />
                      Confirm &amp; Place Order (₹{m.orderPreview.total_amount.toFixed(2)})
                    </button>
                  </div>
                )}

                {m.order && (
                  <button
                    onClick={onGoToOrders}
                    className="inline-flex items-center gap-2 rounded-full bg-emerald-100 px-4 py-2 text-xs font-semibold text-emerald-900 hover:bg-emerald-200 transition"
                  >
                    <CheckCircle2 className="h-4 w-4" />
                    Track Order {m.order.id} ({m.order.status.replace(/_/g, ' ')}) →
                  </button>
                )}
              </div>

              {m.role === 'user' && (
                <div className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-cream-200 text-forest-800">
                  <User className="h-4 w-4" />
                </div>
              )}
            </div>
          ))}

          {loading && liveTrace.length > 0 && (
            <div className="flex flex-wrap gap-1.5 pl-10">
              {liveTrace.map((step, i) => (
                <span key={i} className="inline-flex items-center gap-1 rounded-full bg-forest-800/10 px-2.5 py-0.5 text-[10px] font-medium text-forest-800">
                  <Wrench className="h-2.5 w-2.5" /> {step}
                </span>
              ))}
            </div>
          )}
          <div ref={endRef} />
        </div>

        {/* Input Composer */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            sendMessage(input);
          }}
          className="border-t border-forest-900/10 bg-cream-50/90 p-3 sm:p-4 space-y-1.5"
        >
          {voiceNote && <div className="px-2 text-[11px] font-medium text-forest-800">{voiceNote}</div>}
          <div className="flex gap-2">
            <button
              type="button"
              onClick={toggleVoiceInput}
              title={listening ? 'Stop listening' : 'Speak in selected language'}
              className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-full border transition ${
                listening
                  ? 'animate-pulse bg-rose-600 border-rose-600 text-white'
                  : 'bg-white border-forest-900/15 text-forest-800 hover:bg-limeaccent-400/25'
              }`}
            >
              {listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
            </button>
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask in English, Tamil, Tanglish, Hindi, or Hinglish…"
              className="flex-1 rounded-full border border-forest-900/15 bg-white px-4 py-2.5 text-sm text-forest-950 outline-none focus:border-forest-800 focus:ring-2 focus:ring-limeaccent-400/50"
            />
            <button type="submit" disabled={loading || !input.trim()} className="btn-primary px-5">
              <Send className="h-4 w-4" />
              <span className="hidden sm:inline">Send</span>
            </button>
          </div>
        </form>
      </div>

      {/* Live Cart Panel + Suggested Prompts */}
      <div className="lg:col-span-4 space-y-4">
        <div className="glass-panel rounded-3xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="font-display text-base font-bold text-forest-950 flex items-center gap-2">
              <ShoppingBag className="h-4 w-4 text-forest-800" /> Live Cart Panel
            </h3>
            <span className="rounded-full bg-forest-800/10 px-2.5 py-0.5 text-xs font-semibold text-forest-800">
              {cart?.item_count || 0} item(s)
            </span>
          </div>
          <div className="rounded-xl bg-cream-100 px-3 py-1.5 text-[11px] text-forest-900">
            <span className="font-semibold">Customer:</span> {cart?.customer_name || user?.name || 'Guest'} • {user?.city}
          </div>
          {cart?.items?.length ? (
            <div className="space-y-2.5 text-xs">
              <p className="font-semibold text-forest-800">{cart.restaurant_name}</p>
              {cart.items.map((item) => (
                <div key={item.dish_id} className="flex items-center justify-between gap-2 rounded-xl bg-white/80 px-2.5 py-2 border border-forest-900/5">
                  <div className="min-w-0">
                    <div className="font-semibold text-forest-950 truncate">{item.dish_name}</div>
                    <div className="text-[10px] text-forest-800/65">₹{item.unit_price.toFixed(0)} each</div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      onClick={() =>
                        item.quantity <= 1
                          ? handleCartInlineMutate({ action: 'remove', dish_id: item.dish_id })
                          : handleCartInlineMutate({ action: 'update', dish_id: item.dish_id, quantity: item.quantity - 1 })
                      }
                      className="flex h-6 w-6 items-center justify-center rounded-full bg-cream-200 hover:bg-forest-800 hover:text-cream-50 transition"
                    >
                      <Minus className="h-3 w-3" />
                    </button>
                    <span className="w-4 text-center font-bold">{item.quantity}</span>
                    <button
                      onClick={() => handleCartInlineMutate({ action: 'update', dish_id: item.dish_id, quantity: item.quantity + 1 })}
                      className="flex h-6 w-6 items-center justify-center rounded-full bg-cream-200 hover:bg-forest-800 hover:text-cream-50 transition"
                    >
                      <Plus className="h-3 w-3" />
                    </button>
                  </div>
                </div>
              ))}
              <div className="space-y-1 border-t border-forest-900/10 pt-2 text-[11px] text-forest-800/80">
                <div className="flex justify-between"><span>Subtotal</span><span>₹{cart.subtotal.toFixed(2)}</span></div>
                <div className="flex justify-between"><span>GST + Delivery</span><span>₹{(cart.tax_amount + cart.delivery_fee).toFixed(2)}</span></div>
              </div>
              <div className="flex justify-between font-bold text-forest-950 text-sm">
                <span>Est. Total</span>
                <span>₹{cart.total_amount.toFixed(2)}</span>
              </div>
              <div className="flex gap-2">
                <button
                  onClick={() => handleCartInlineMutate({ action: 'clear' })}
                  className="btn-ghost text-xs py-2 px-3"
                >
                  Clear
                </button>
                <button
                  onClick={() => sendMessage('Preview my order')}
                  className="btn-accent flex-1 text-xs py-2"
                >
                  Preview Order
                </button>
              </div>
            </div>
          ) : (
            <p className="text-xs text-forest-800/70">
              Your cart is empty. Ask Genie in any language or click <strong>Add</strong> on a dish card.
            </p>
          )}
        </div>

        <div className="glass-panel rounded-3xl p-5 space-y-2.5">
          <h3 className="font-display text-base font-bold text-forest-950">Try Multilingual &amp; Multi-Turn</h3>
          <div className="flex flex-col gap-1.5">
            {QUICK_PROMPTS.map((p) => (
              <button
                key={p}
                onClick={() => sendMessage(p)}
                className="rounded-2xl border border-forest-900/10 bg-white/80 px-3 py-1.5 text-left text-xs font-medium text-forest-900 transition hover:bg-limeaccent-400/20 hover:border-forest-800/25"
              >
                {p}
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
