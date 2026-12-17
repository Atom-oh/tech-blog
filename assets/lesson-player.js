(() => {
  const lesson = document.querySelector('#practice');
  const summary = document.querySelector('.short-lesson');
  const video = lesson.querySelector('video');

  lesson.querySelectorAll('[data-second]').forEach(link => {
    link.addEventListener('click', event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      const seek = () => { video.currentTime = Number(link.dataset.second); };
      if (video.readyState >= HTMLMediaElement.HAVE_METADATA) {
        seek();
      } else {
        // Wait for the browser to pick the supported MP4 or WebM source.
        video.onloadedmetadata = () => {
          video.onloadedmetadata = null;
          seek();
        };
      }
      video.play().catch(() => video.focus());
      video.scrollIntoView({block: 'center'});
    });
  });

  function revealSummary() {
    if (location.hash !== '#explainer') return;
    if (summary) summary.open = true;
    else lesson.scrollIntoView();
  }
  revealSummary();
  window.addEventListener('hashchange', revealSummary);
  if (!summary) return;
  summary.addEventListener('toggle', () => {
    if (summary.open) {
      video.pause();
    } else {
      summary.querySelector('video')?.pause();
      const frame = summary.querySelector('iframe');
      if (frame) frame.src = frame.src;
    }
  });
  video.addEventListener('play', () => { summary.open = false; });
})();
