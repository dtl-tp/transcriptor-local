(function (root, factory) {
  const api = factory(root);
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  } else {
    root.NanoMinutesEngine = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function (globalScope) {
  'use strict';

  const LM_LANGUAGE_OPTIONS = {
    expectedInputs: [{ type: 'text', languages: ['es'] }],
    expectedOutputs: [{ type: 'text', languages: ['es'] }],
  };

  const SUMMARIZER_LANGUAGE_OPTIONS = {
    type: 'key-points',
    format: 'markdown',
    length: 'medium',
    expectedInputLanguages: ['es'],
    outputLanguage: 'es',
  };

  function normalizeAvailability(rawStatus) {
    const val = String(rawStatus || '').toLowerCase().trim();
    if (val === 'available' || val === 'readily') return 'available';
    if (val === 'downloadable' || val === 'downloading' || val === 'after-download') {
      return 'downloadable';
    }
    return 'unavailable';
  }

  async function checkApiAvailability(apiObj, options) {
    if (!apiObj || typeof apiObj.availability !== 'function') {
      return 'unavailable';
    }
    try {
      const status = await apiObj.availability(options);
      return normalizeAvailability(status);
    } catch (err) {
      if (err && err.name === 'TypeError') {
        try {
          const fallbackStatus = await apiObj.availability();
          return normalizeAvailability(fallbackStatus);
        } catch (_) {
          return 'unavailable';
        }
      }
      return 'unavailable';
    }
  }

  async function detectCapabilities(env = globalScope) {
    const target = env || globalScope;
    const isSecureContext = Boolean(target && target.isSecureContext);
    const languageModel = await checkApiAvailability(target && target.LanguageModel, LM_LANGUAGE_OPTIONS);
    const summarizer = await checkApiAvailability(target && target.Summarizer, SUMMARIZER_LANGUAGE_OPTIONS);

    const canUseNano =
      languageModel === 'available' ||
      languageModel === 'downloadable' ||
      summarizer === 'available' ||
      summarizer === 'downloadable';

    const readyImmediately = languageModel === 'available' || summarizer === 'available';

    return {
      isSecureContext,
      languageModel,
      summarizer,
      canUseNano,
      readyImmediately,
      recommendedEngine: canUseNano ? 'chrome-nano' : 'fallback',
    };
  }

  function throwIfAborted(signal) {
    if (signal && signal.aborted) {
      const err = new Error('Generación de acta cancelada por el usuario.');
      err.name = 'AbortError';
      throw err;
    }
  }

  function safeDestroy(session) {
    if (session && typeof session.destroy === 'function') {
      try {
        session.destroy();
      } catch (_) {
        // Ignorar errores al liberar sesión del modelo local
      }
    }
  }

  function stripCodeFences(text) {
    let cleaned = String(text || '').trim();
    const fenceMatch = cleaned.match(/^```(?:markdown|md)?\s*\r?\n([\s\S]*?)\r?\n?```$/i);
    if (fenceMatch) {
      cleaned = fenceMatch[1].trim();
    }
    cleaned = cleaned.replace(/^(\s*)(?:[-*]\s+)+(\[[ xX]\])/gm, '$1- $2');
    cleaned = cleaned.replace(/^(\s*)\*\s+/gm, '$1- ');
    return cleaned;
  }

  function splitByLines(block, maxChars) {
    const lines = block.split(/\r?\n/);
    const pieces = [];
    let current = '';

    for (const line of lines) {
      if (line.length > maxChars) {
        if (current) {
          pieces.push(current);
          current = '';
        }
        for (let i = 0; i < line.length; i += maxChars) {
          pieces.push(line.slice(i, i + maxChars));
        }
        continue;
      }

      const candidate = current ? `${current}\n${line}` : line;
      if (candidate.length <= maxChars) {
        current = candidate;
      } else {
        if (current) pieces.push(current);
        current = line;
      }
    }

    if (current) pieces.push(current);
    return pieces;
  }

  function splitTranscriptIntoChunks(transcriptText, maxChars = 4500) {
    const text = String(transcriptText || '').trim();
    if (!text) return [];
    const limit = Math.max(200, Number(maxChars) || 4500);
    if (text.length <= limit) return [text];

    const paragraphs = text.split(/\r?\n\r?\n/);
    const chunks = [];
    let current = '';

    for (const para of paragraphs) {
      const trimmedPara = para.trim();
      if (!trimmedPara) continue;

      if (trimmedPara.length > limit) {
        if (current) {
          chunks.push(current);
          current = '';
        }
        const subChunks = splitByLines(trimmedPara, limit);
        chunks.push(...subChunks);
        continue;
      }

      const candidate = current ? `${current}\n\n${trimmedPara}` : trimmedPara;
      if (candidate.length <= limit) {
        current = candidate;
      } else {
        if (current) chunks.push(current);
        current = trimmedPara;
      }
    }

    if (current) chunks.push(current);
    return chunks;
  }

  async function estimateTokenCount(session, text) {
    const content = String(text || '');
    if (session && typeof session.measureInputUsage === 'function') {
      try {
        const measured = await session.measureInputUsage(content);
        if (typeof measured === 'number' && !Number.isNaN(measured)) {
          return measured;
        }
      } catch (_) {
        // Usar estimación heurística si measureInputUsage falla
      }
    }
    return Math.ceil(content.length / 3.2);
  }

  function buildReduceSystemPrompt(template) {
    const tplName = (template && template.name) || 'Estándar / Ejecutiva';
    const tplInstructions =
      (template && template.instructions) ||
      'Estructura obligatoria en Markdown:\n  ## Resumen Ejecutivo\n  ## Temas Tratados\n  ## Decisiones Tomadas\n  ## Tareas y Próximos Pasos';

    return (
      'Eres un secretario ejecutivo experto. Redacta un ACTA DE REUNIÓN estructurada, precisa y profesional en español neutro.\n' +
      `Plantilla seleccionada: ${tplName}.\n\n` +
      'Reglas estrictas:\n' +
      '- Utiliza únicamente información presente en los apuntes y en la transcripción proporcionada.\n' +
      '- No inventes nombres, fechas, cifras ni acuerdos no mencionados.\n' +
      '- NUNCA copies etiquetas técnicas de canal como "Interlocutor (Llamada)" o "Tú (Micrófono)" en la redacción del acta; si se identifican nombres reales en el título, apuntes o conversación úsalos, y si no, redacta de forma natural e impersonal ("Se expuso que...", "Se acordó...") o con referencias neutras ("el interlocutor", "el participante", "el equipo").\n' +
      '- Entrega EXCLUSIVAMENTE el acta en formato Markdown siguiendo exactamente estas indicaciones de estructura:\n' +
      `${tplInstructions}`
    );
  }

  function buildSinglePassUserPrompt({ title, scratchpadNotes, transcriptText, template }) {
    const notes = String(scratchpadNotes || '').trim() || '(Sin apuntes manuales)';
    const transcript = String(transcriptText || '').trim() || '(Transcripción no disponible)';
    const tplName = (template && template.name) || 'Estándar / Ejecutiva';

    return (
      `Reunión: ${title || 'Reunión sin título'}\n` +
      `Formato de acta: ${tplName}\n\n` +
      '1. APUNTES MANUALES DEL USUARIO (máxima prioridad):\n' +
      `"""\n${notes}\n"""\n\n` +
      '2. TRANSCRIPCIÓN COMPLETA CON ORADORES Y MARCAS DE TIEMPO:\n' +
      `"""\n${transcript}\n"""\n\n` +
      'Redacta el acta final en Markdown respetando las secciones solicitadas.'
    );
  }

  function buildMapUserPrompt({ title, scratchpadNotes, chunkText, chunkIndex, totalChunks }) {
    const notes = String(scratchpadNotes || '').trim();
    const notesHint = notes ? `Apuntes de referencia del usuario:\n${notes}\n\n` : '';

    return (
      `Reunión: ${title || 'Reunión sin título'} (Bloque ${chunkIndex + 1} de ${totalChunks})\n\n` +
      notesHint +
      'Fragmento de transcripción:\n' +
      `"""\n${chunkText}\n"""\n\n` +
      'Extrae en español de forma concisa y factual en viñetas Markdown:\n' +
      '- Temas clave tratados y datos o cifras relevantes.\n' +
      '- Decisiones o acuerdos explícitos.\n' +
      '- Tareas o compromisos detectados (indicando responsable si se menciona).\n' +
      'No inventes información.'
    );
  }

  function buildReduceUserPrompt({ title, scratchpadNotes, partialSummaries, template }) {
    const notes = String(scratchpadNotes || '').trim() || '(Sin apuntes manuales)';
    const combined = (partialSummaries || [])
      .map((s, idx) => `### Bloque ${idx + 1}\n${String(s || '').trim()}`)
      .join('\n\n');
    const tplName = (template && template.name) || 'Estándar / Ejecutiva';

    return (
      `Reunión: ${title || 'Reunión sin título'}\n` +
      `Formato de acta solicitado: ${tplName}\n\n` +
      '1. APUNTES MANUALES DEL USUARIO:\n' +
      `"""\n${notes}\n"""\n\n` +
      '2. RESÚMENES PARCIALES EXTRAÍDOS DE TODA LA TRANSCRIPCIÓN:\n' +
      `"""\n${combined}\n"""\n\n` +
      'Integra toda la información sin duplicar ni inventar datos y entrega el acta definitiva en Markdown.'
    );
  }

  async function runMapConsolidation({ title, partialSummaries, maxCharsPerChunk, signal, env, onProgress }) {
    let current = partialSummaries.slice();
    let round = 1;

    while (current.join('\n\n').length > maxCharsPerChunk && current.length > 1) {
      const next = [];
      const batchSize = 4;
      const totalBatches = Math.ceil(current.length / batchSize);

      for (let b = 0; b < totalBatches; b++) {
        throwIfAborted(signal);
        const slice = current.slice(b * batchSize, (b + 1) * batchSize);
        if (slice.length === 1) {
          next.push(slice[0]);
          continue;
        }

        if (onProgress) {
          onProgress({
            stage: 'consolidate',
            current: b + 1,
            total: totalBatches,
            percent: 88,
            message: `Consolidando resúmenes parciales (ronda ${round}, lote ${b + 1}/${totalBatches})...`,
          });
        }

        const session = await env.LanguageModel.create({
          ...LM_LANGUAGE_OPTIONS,
          initialPrompts: [
            {
              role: 'system',
              content:
                'Consolida notas parciales de una reunión en español sin perder decisiones, cifras ni tareas con responsables.',
            },
          ],
          temperature: 0.2,
          topK: 3,
          signal,
        });

        try {
          const promptText =
            `Reunión: ${title || 'Reunión'}\n` +
            'Consolida estos resúmenes parciales eliminando redundancias:\n\n' +
            slice.map((item, idx) => `#### Parte ${idx + 1}\n${item}`).join('\n\n');
          const consolidated = await session.prompt(promptText, { signal });
          next.push(String(consolidated || '').trim());
        } finally {
          safeDestroy(session);
        }
      }

      if (next.length >= current.length) break;
      current = next;
      round++;
    }

    return current;
  }

  async function runWithLanguageModel({ title, scratchpadNotes, transcriptText, template, signal, onProgress, env }) {
    throwIfAborted(signal);

    const systemPrompt = buildReduceSystemPrompt(template);
    const probeSession = await env.LanguageModel.create({
      ...LM_LANGUAGE_OPTIONS,
      initialPrompts: [{ role: 'system', content: systemPrompt }],
      temperature: 0.2,
      topK: 3,
      signal,
    });

    let useMapReduce = false;
    let safeInputBudget = 2400;
    const singlePassPrompt = buildSinglePassUserPrompt({
      title,
      scratchpadNotes,
      transcriptText,
      template,
    });

    try {
      throwIfAborted(signal);
      const inputQuota = Number(probeSession.inputQuota || probeSession.maxTokens || 4096);
      const baseUsage = Number(probeSession.inputUsage || probeSession.tokensSoFar || 0);
      safeInputBudget = Math.max(800, Math.floor((inputQuota - baseUsage) * 0.68));

      const tokens = await estimateTokenCount(probeSession, singlePassPrompt);
      if (tokens <= safeInputBudget) {
        if (onProgress) {
          onProgress({
            stage: 'single-pass',
            current: 1,
            total: 1,
            percent: 50,
            message: 'Generando acta en local con Chrome Gemini Nano...',
          });
        }
        const raw = await probeSession.prompt(singlePassPrompt, { signal });
        return {
          markdown: stripCodeFences(raw),
          mode: 'language-model-single',
          chunks: 1,
        };
      }
      useMapReduce = true;
    } finally {
      safeDestroy(probeSession);
    }

    if (!useMapReduce) {
      throw new Error('No se pudo completar la generación con LanguageModel.');
    }

    const maxCharsPerChunk = Math.max(1600, Math.floor(safeInputBudget * 2.5));
    let chunks = splitTranscriptIntoChunks(transcriptText, maxCharsPerChunk);
    if (chunks.length === 0) {
      chunks = [String(scratchpadNotes || '').trim()];
    }

    const partialSummaries = [];
    for (let i = 0; i < chunks.length; i++) {
      throwIfAborted(signal);
      if (onProgress) {
        onProgress({
          stage: 'map',
          current: i + 1,
          total: chunks.length,
          percent: Math.round(((i + 0.5) / (chunks.length + 1)) * 90),
          message: `Analizando bloque ${i + 1} de ${chunks.length} con Gemini Nano...`,
        });
      }

      const mapSession = await env.LanguageModel.create({
        ...LM_LANGUAGE_OPTIONS,
        initialPrompts: [
          {
            role: 'system',
            content:
              'Eres un asistente analítico de reuniones. Extrae de forma concisa y factual en español los temas, acuerdos, datos y tareas de cada fragmento. No repitas etiquetas técnicas como "Interlocutor (Llamada)" o "Tú (Micrófono)"; usa nombres reales si constan o referencias neutras/impersonales.',
          },
        ],
        temperature: 0.2,
        topK: 3,
        signal,
      });

      try {
        const mapPrompt = buildMapUserPrompt({
          title,
          scratchpadNotes: i === 0 ? scratchpadNotes : '',
          chunkText: chunks[i],
          chunkIndex: i,
          totalChunks: chunks.length,
        });
        const summary = await mapSession.prompt(mapPrompt, { signal });
        partialSummaries.push(String(summary || '').trim());
      } finally {
        safeDestroy(mapSession);
      }
    }

    const consolidatedSummaries = await runMapConsolidation({
      title,
      partialSummaries,
      maxCharsPerChunk,
      signal,
      env,
      onProgress,
    });

    throwIfAborted(signal);
    if (onProgress) {
      onProgress({
        stage: 'reduce',
        current: 1,
        total: 1,
        percent: 92,
        message: 'Sintetizando acta final con la plantilla seleccionada...',
      });
    }

    const reduceSession = await env.LanguageModel.create({
      ...LM_LANGUAGE_OPTIONS,
      initialPrompts: [{ role: 'system', content: systemPrompt }],
      temperature: 0.2,
      topK: 3,
      signal,
    });

    try {
      const reducePrompt = buildReduceUserPrompt({
        title,
        scratchpadNotes,
        partialSummaries: consolidatedSummaries,
        template,
      });
      const finalRaw = await reduceSession.prompt(reducePrompt, { signal });
      return {
        markdown: stripCodeFences(finalRaw),
        mode: 'language-model-mapreduce',
        chunks: chunks.length,
      };
    } finally {
      safeDestroy(reduceSession);
    }
  }

  function assembleSummarizerMarkdown({ scratchpadNotes, summaryParts, template }) {
    const sections =
      template && Array.isArray(template.sections) && template.sections.length > 0
        ? template.sections
        : ['Resumen Ejecutivo', 'Temas Tratados', 'Decisiones Tomadas', 'Tareas y Próximos Pasos'];

    const lines = [];
    const firstSection = sections[0];
    lines.push(`## ${firstSection}`);
    lines.push(
      'Resumen generado localmente mediante la API integrada `Summarizer` de Chrome.'
    );
    lines.push('');

    if (sections[1]) {
      lines.push(`## ${sections[1]}`);
      const points = summaryParts.filter(Boolean).join('\n');
      lines.push(points || '- Sin puntos adicionales extraídos.');
      lines.push('');
    }

    if (sections[2]) {
      lines.push(`## ${sections[2]}`);
      const notes = String(scratchpadNotes || '').trim();
      if (notes) {
        notes.split(/\r?\n/).forEach((line) => {
          const clean = line.trim();
          if (clean) {
            lines.push(clean.startsWith('-') ? clean : `- ${clean}`);
          }
        });
      } else {
        lines.push('- Revisar puntos clave registrados en la transcripción original.');
      }
      lines.push('');
    }

    for (let i = 3; i < sections.length; i++) {
      lines.push(`## ${sections[i]}`);
      if (i === sections.length - 1) {
        lines.push('- [ ] Revisar y validar los compromisos detallados en el resumen.');
      } else {
        lines.push('- Información adicional disponible en la transcripción completa.');
      }
      lines.push('');
    }

    return lines.join('\n').trim();
  }

  async function runWithSummarizer({ title, scratchpadNotes, transcriptText, template, signal, onProgress, env }) {
    throwIfAborted(signal);
    const sourceText = String(transcriptText || '').trim() || String(scratchpadNotes || '').trim();
    const chunks = splitTranscriptIntoChunks(sourceText, 6000);
    const summarizer = await env.Summarizer.create({
      ...SUMMARIZER_LANGUAGE_OPTIONS,
      sharedContext: `Reunión: ${title || 'Reunión sin título'}`,
      signal,
    });

    const summaryParts = [];
    try {
      for (let i = 0; i < chunks.length; i++) {
        throwIfAborted(signal);
        if (onProgress) {
          onProgress({
            stage: 'summarizer',
            current: i + 1,
            total: chunks.length,
            percent: Math.round(((i + 1) / chunks.length) * 90),
            message: `Resumiendo bloque ${i + 1} de ${chunks.length} con Chrome Summarizer...`,
          });
        }
        const out = await summarizer.summarize(chunks[i], { signal });
        summaryParts.push(stripCodeFences(out));
      }
    } finally {
      safeDestroy(summarizer);
    }

    return {
      markdown: assembleSummarizerMarkdown({ scratchpadNotes, summaryParts, template }),
      mode: 'summarizer-fallback',
      chunks: chunks.length,
    };
  }

  async function generateMinutes({
    title = 'Reunión',
    scratchpadNotes = '',
    transcriptText = '',
    template = null,
    signal = undefined,
    onProgress = null,
    env = globalScope,
  } = {}) {
    const target = env || globalScope;
    const hasTranscript = Boolean(String(transcriptText || '').trim());
    const hasNotes = Boolean(String(scratchpadNotes || '').trim());

    if (!hasTranscript && !hasNotes) {
      throw new Error('No hay transcripción ni apuntes disponibles para generar el acta.');
    }

    throwIfAborted(signal);
    const caps = await detectCapabilities(target);

    if (caps.languageModel === 'available' || caps.languageModel === 'downloadable') {
      try {
        return await runWithLanguageModel({
          title,
          scratchpadNotes,
          transcriptText,
          template,
          signal,
          onProgress,
          env: target,
        });
      } catch (err) {
        if ((err && err.name === 'AbortError') || (signal && signal.aborted)) {
          throwIfAborted(signal);
          throw err;
        }
        if (caps.summarizer !== 'available' && caps.summarizer !== 'downloadable') {
          throw err;
        }
      }
    }

    if (caps.summarizer === 'available' || caps.summarizer === 'downloadable') {
      return await runWithSummarizer({
        title,
        scratchpadNotes,
        transcriptText,
        template,
        signal,
        onProgress,
        env: target,
      });
    }

    throw new Error(
      'Chrome Gemini Nano no está disponible en este navegador. Selecciona "Ollama (Local)" o "Respaldo Extractivo (Sin IA)".'
    );
  }

  return {
    LM_LANGUAGE_OPTIONS,
    SUMMARIZER_LANGUAGE_OPTIONS,
    normalizeAvailability,
    detectCapabilities,
    stripCodeFences,
    splitTranscriptIntoChunks,
    estimateTokenCount,
    buildReduceSystemPrompt,
    buildSinglePassUserPrompt,
    buildMapUserPrompt,
    buildReduceUserPrompt,
    generateMinutes,
  };
});
