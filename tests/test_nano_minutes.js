'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const NanoMinutesEngine = require('../src/presentation/static/nano_minutes.js');

test('detectCapabilities checks availability with explicit Spanish output language', async () => {
  let receivedLmOpts = null;
  let receivedSumOpts = null;

  const capsReady = await NanoMinutesEngine.detectCapabilities({
    isSecureContext: true,
    LanguageModel: {
      availability: async (opts) => {
        receivedLmOpts = opts;
        return 'available';
      },
    },
    Summarizer: {
      availability: async (opts) => {
        receivedSumOpts = opts;
        return 'downloadable';
      },
    },
  });

  assert.equal(capsReady.isSecureContext, true);
  assert.equal(capsReady.languageModel, 'available');
  assert.equal(capsReady.summarizer, 'downloadable');
  assert.equal(capsReady.canUseNano, true);
  assert.equal(capsReady.readyImmediately, true);
  assert.equal(capsReady.recommendedEngine, 'chrome-nano');
  assert.deepEqual(receivedLmOpts.expectedOutputs, [{ type: 'text', languages: ['es'] }]);
  assert.equal(receivedSumOpts.outputLanguage, 'es');

  const capsUnavailable = await NanoMinutesEngine.detectCapabilities({
    isSecureContext: true,
  });
  assert.equal(capsUnavailable.languageModel, 'unavailable');
  assert.equal(capsUnavailable.summarizer, 'unavailable');
  assert.equal(capsUnavailable.canUseNano, false);
  assert.equal(capsUnavailable.recommendedEngine, 'fallback');
});

test('splitTranscriptIntoChunks preserves all speaker turns and splits oversized lines safely', () => {
  const turns = Array.from({ length: 12 }, (_, i) => `[00:0${i}] Tú: Turno número ${i + 1} con detalles clave.`).join('\n\n');
  const chunks = NanoMinutesEngine.splitTranscriptIntoChunks(turns, 220);

  assert.ok(chunks.length > 1);
  chunks.forEach((c) => assert.ok(c.length <= 220));
  const rejoined = chunks.join('\n\n');
  for (let i = 1; i <= 12; i++) {
    assert.ok(rejoined.includes(`Turno número ${i}`), `Missing turn ${i}`);
  }

  const hugeSingleLine = 'A'.repeat(550);
  const splitHuge = NanoMinutesEngine.splitTranscriptIntoChunks(hugeSingleLine, 200);
  assert.deepEqual(splitHuge.map((s) => s.length), [200, 200, 150]);
});

test('generateMinutes single-pass uses Spanish options, strips markdown fences and destroys session', async () => {
  let createOpts = null;
  let destroyedCount = 0;

  const mockEnv = {
    isSecureContext: true,
    LanguageModel: {
      availability: async () => 'available',
      create: async (opts) => {
        createOpts = opts;
        return {
          inputQuota: 4096,
          inputUsage: 100,
          measureInputUsage: async () => 500,
          prompt: async () => '```markdown\n## Resumen Ejecutivo\nTodo acordado.\n```',
          destroy: () => {
            destroyedCount++;
          },
        };
      },
    },
  };

  const progressEvents = [];
  const res = await NanoMinutesEngine.generateMinutes({
    title: 'Reunión Corta',
    scratchpadNotes: '- Revisar plan',
    transcriptText: '[00:01] Tú: Aprobamos el plan.',
    template: {
      id: 'standard',
      name: 'Estándar / Ejecutiva',
      instructions: '## Resumen Ejecutivo',
    },
    onProgress: (ev) => progressEvents.push(ev),
    env: mockEnv,
  });

  assert.equal(res.mode, 'language-model-single');
  assert.equal(res.chunks, 1);
  assert.equal(res.markdown, '## Resumen Ejecutivo\nTodo acordado.');
  assert.deepEqual(createOpts.expectedOutputs, [{ type: 'text', languages: ['es'] }]);
  assert.ok(createOpts.initialPrompts[0].content.includes('Interlocutor (Llamada)'));
  assert.ok(createOpts.initialPrompts[0].content.includes('NUNCA copies etiquetas'));
  assert.equal(destroyedCount, 1);
  assert.equal(progressEvents[0].stage, 'single-pass');

  assert.equal(
    NanoMinutesEngine.stripCodeFences('```markdown\n* **Tema A**: detalle\n* Punto B\n- - [ ] Tarea duplicada\n* - [x] Hecha\n```'),
    '- **Tema A**: detalle\n- Punto B\n- [ ] Tarea duplicada\n- [x] Hecha'
  );
});

test('generateMinutes Map-Reduce chunks long transcript, destroys every session and injects template + notes', async () => {
  const createdSessions = [];
  const promptInputs = [];
  let probeCall = 0;

  const longTranscript = Array.from(
    { length: 40 },
    (_, i) => `[00:${String(i).padStart(2, '0')}] Interlocutor: Acuerdo ${i + 1} sobre arquitectura y entregas.`
  ).join('\n\n');

  const mockEnv = {
    isSecureContext: true,
    LanguageModel: {
      availability: async () => 'available',
      create: async (opts) => {
        const idx = probeCall++;
        const sessionRecord = { idx, system: opts.initialPrompts?.[0]?.content || '', destroyed: false };
        createdSessions.push(sessionRecord);

        return {
          inputQuota: 1500,
          inputUsage: 100,
          measureInputUsage: async () => 3000, // Forces Map-Reduce
          prompt: async (text) => {
            promptInputs.push({ idx, text });
            if (idx === createdSessions.length - 1 && text.includes('RESÚMENES PARCIALES')) {
              return '## Contexto Técnico\nConsolidado.\n\n## Riesgos y Tareas Técnicas\n- [ ] [Ana]: Validar despliegue';
            }
            return `- Punto parcial del bloque ${idx}`;
          },
          destroy: () => {
            sessionRecord.destroyed = true;
          },
        };
      },
    },
  };

  const progressStages = [];
  const res = await NanoMinutesEngine.generateMinutes({
    title: 'Sesión Larga',
    scratchpadNotes: 'Nota prioritaria: Fecha límite viernes',
    transcriptText: longTranscript,
    template: {
      id: 'technical',
      name: 'Técnica / Arquitectura y Soluciones',
      instructions: '## Contexto Técnico\n## Riesgos y Tareas Técnicas',
    },
    onProgress: (ev) => progressStages.push(ev.stage),
    env: mockEnv,
  });

  assert.equal(res.mode, 'language-model-mapreduce');
  assert.ok(res.chunks >= 2);
  assert.ok(createdSessions.length >= 4); // 1 probe + >=2 map + 1 reduce
  createdSessions.forEach((s) => assert.equal(s.destroyed, true, `Session ${s.idx} not destroyed`));

  const reduceSession = createdSessions[createdSessions.length - 1];
  assert.ok(reduceSession.system.includes('## Contexto Técnico'));
  const reduceInput = promptInputs[promptInputs.length - 1].text;
  assert.ok(reduceInput.includes('Nota prioritaria: Fecha límite viernes'));
  assert.ok(progressStages.includes('map'));
  assert.ok(progressStages.includes('reduce'));
});

test('generateMinutes aborts mid-Map cleanly and rejects with AbortError', async () => {
  const controller = new AbortController();
  let destroyedCount = 0;
  let sessionCounter = 0;

  const longTranscript = Array.from(
    { length: 40 },
    (_, i) => `[00:${String(i).padStart(2, '0')}] Tú: Intervención extensa número ${i + 1} para forzar bloques.`
  ).join('\n\n');

  const mockEnv = {
    isSecureContext: true,
    LanguageModel: {
      availability: async () => 'available',
      create: async () => {
        const myIndex = sessionCounter++;
        return {
          inputQuota: 1500,
          inputUsage: 100,
          measureInputUsage: async () => 5000,
          prompt: async () => {
            if (myIndex === 1) {
              controller.abort();
              const abortErr = new Error('Aborted');
              abortErr.name = 'AbortError';
              throw abortErr;
            }
            return '- resumen';
          },
          destroy: () => {
            destroyedCount++;
          },
        };
      },
    },
  };

  await assert.rejects(
    () =>
      NanoMinutesEngine.generateMinutes({
        title: 'Cancelación',
        transcriptText: longTranscript,
        signal: controller.signal,
        env: mockEnv,
      }),
    (err) => err && err.name === 'AbortError'
  );
  assert.equal(destroyedCount, sessionCounter);
});

test('generateMinutes falls back to Summarizer with outputLanguage es when LanguageModel is unavailable', async () => {
  let summarizerOpts = null;
  let summarizerDestroyed = false;

  const mockEnv = {
    isSecureContext: true,
    LanguageModel: {
      availability: async () => 'unavailable',
    },
    Summarizer: {
      availability: async () => 'available',
      create: async (opts) => {
        summarizerOpts = opts;
        return {
          summarize: async () => '- Revisado despliegue en Windows y Chrome.',
          destroy: () => {
            summarizerDestroyed = true;
          },
        };
      },
    },
  };

  const res = await NanoMinutesEngine.generateMinutes({
    title: 'Reunión Fallback Summarizer',
    scratchpadNotes: 'Revisar entrega viernes',
    transcriptText: '[00:01] Tú: Todo preparado.',
    template: {
      id: 'one_on_one',
      name: '1:1 / Reunión Rápida',
      sections: ['Objetivo y Contexto', 'Puntos Clave Conversados', 'Acuerdos y Feedback', 'Próximos Pasos'],
    },
    env: mockEnv,
  });

  assert.equal(res.mode, 'summarizer-fallback');
  assert.equal(summarizerOpts.outputLanguage, 'es');
  assert.equal(summarizerDestroyed, true);
  assert.ok(res.markdown.includes('## Objetivo y Contexto'));
  assert.ok(res.markdown.includes('## Puntos Clave Conversados'));
  assert.ok(res.markdown.includes('Revisado despliegue en Windows y Chrome.'));
  assert.ok(res.markdown.includes('Revisar entrega viernes'));
});
