(() => {
  const getText = (el) => (el ? el.innerText.replace(/\s+/g, ' ').trim() : '');
  const questions = [...document.querySelectorAll('.question')];

  return questions.map((block, idx) => {
    const titleEl = block.querySelector('.question-title, .quiz-question-title, h3, h4');
    let prompt = '';
    if (titleEl) {
      const clone = titleEl.cloneNode(true);
      clone.querySelectorAll('iframe, img, audio').forEach((el) => el.remove());
      prompt = getText(clone);
    }
    if (!prompt) {
      const firstLine = block.innerText.split('\n').map(s => s.trim()).find(s => /^\d+\./.test(s));
      prompt = firstLine || '';
    }

    const imageUrls = [...block.querySelectorAll('img')]
      .map((img) => img.src)
      .filter((src) => src && !src.startsWith('data:'));

    const mediaHtml = imageUrls.length
      ? imageUrls.map((src) => `<img src="${src}" alt="">`).join('\n')
      : '';

    let passage = '';
    for (const sel of ['.question-content', '.question-desc', '.quiz-question-content']) {
      const el = block.querySelector(sel);
      if (el) {
        passage = getText(el);
        if (passage.length > 10) break;
      }
    }

    const passageHtml = (() => {
      for (const sel of ['.question-content', '.question-desc', '.quiz-question-content']) {
        const el = block.querySelector(sel);
        if (el && el.innerHTML.trim().length > 20) return el.innerHTML;
      }
      return mediaHtml;
    })();

    const audioEl = block.querySelector('audio');
    const audioSrc =
      audioEl?.querySelector('source')?.src ||
      audioEl?.src ||
      block.querySelector('[data-audio] source, .lp-audio source')?.src ||
      '';

    const iframeEl = block.querySelector('iframe[src*="drive.google.com"], iframe[src*=".mp3"]');
    const iframeSrc = iframeEl?.src || '';

    const optionEls = [
      ...block.querySelectorAll(
        '.answer-options li, .question-options li, label.answer-option, .answer-option'
      ),
    ];
    const options = [];
    let correctIndex = -1;
    optionEls.forEach((el) => {
      const text = getText(el)
        .replace(/^\s*[A-D][\.\)]\s*/i, '')
        .replace(/^\s*\d+[\.\)]\s*/, '')
        .trim();
      if (!text || options.includes(text)) return;
      const i = options.length;
      options.push(text);
      const cls = (el.className || '') + ' ' + (el.parentElement?.className || '');
      const style = window.getComputedStyle(el);
      const colors = style.borderColor + style.outlineColor + style.backgroundColor;
      if (/correct|right|true|answered/i.test(cls) ||
          /rgb\(\s*0,\s*128|rgb\(\s*34,\s*139|#008000|#22c55e|green/i.test(colors)) {
        correctIndex = i;
      }
    });

    let explanation = '';
    for (const sel of [
      '.question-explanation', '.answer-explanation', '.lp-answer-explanation',
      '.quiz-question-explanation', '.question-result',
    ]) {
      const el = block.querySelector(sel);
      if (el) {
        explanation = getText(el)
          .replace(/^Explanation:\s*/i, '')
          .replace(/^Explication\s*:\s*/i, '')
          .trim();
        if (explanation.length > 10) break;
      }
    }
    if (!explanation) {
      const m = block.innerText.match(
        /Explanation:\s*([\s\S]*?)(?=\n\d+\/\d+ point|\nPoints|\nScore|$)/i
      );
      if (m) explanation = m[1].trim();
    }

    return {
      number: idx + 1,
      prompt,
      passage,
      passageHtml,
      mediaHtml,
      imageUrls,
      audioSrc,
      iframeSrc,
      options,
      correctIndex,
      explanation,
    };
  });
})()
