(() => {
  const lab = document.querySelector('.eks-lab');
  if (!lab) return;
  const find = selector => lab.querySelector(selector);
  const number = value => value.toLocaleString('en-US');
  const money = value => '$' + value.toFixed(2);

  function spotTimeline(signal, duration) {
    const finish = signal + duration;
    return { signal, finish, margin: 120 - finish };
  }

  function renderSpot() {
    const hook = find('#hook')?.valueAsNumber ?? 0;
    const hookLabel = find('output[for="hook"]');
    if (hookLabel) hookLabel.value = hook + '초';
    find('#session').max = Math.min(60, 65 - hook);
    const session = find('#session').valueAsNumber;
    const ready = find('#ready').valueAsNumber;
    find('output[for="session"]').value = session + '초';
    find('output[for="ready"]').value = ready + '초';
    const batches = Array.from({length: 5}, (_, i) => spotTimeline(i * 25 + hook, session));
    const delay = find('#delay')?.valueAsNumber ?? 3;
    const delayLabel = find('output[for="delay"]');
    if (delayLabel) delayLabel.value = delay + '초';
    const surge = spotTimeline(ready + delay + hook, session);
    const percent = seconds => (seconds / 185 * 100) + '%';
    const plot = find('.plot');
    plot.style.setProperty('--cut', percent(120));
    const rows = [...batches, surge];
    plot.querySelectorAll('.rail').forEach((rail, i) => {
      const { signal, finish, margin } = rows[i];
      const safe = rail.firstElementChild;
      safe.style.left = percent(signal);
      safe.style.width = percent(Math.max(0, Math.min(120, finish) - signal));
      const over = rail.lastElementChild;
      const missedStart = Math.max(120, signal);
      over.style.left = percent(missedStart);
      over.style.width = percent(Math.max(0, finish - missedStart));
      const result = rail.nextElementSibling;
      result.textContent = finish + '초';
      result.className = margin > 0 ? 'early' : 'late';
      rail.setAttribute('aria-label', signal + '초에 종료 신호, ' +
        (margin > 0 ? margin + '초 여유' : margin === 0 ? '회수 시각과 일치' : -margin + '초 초과'));
    });

    const complete = batches.filter(row => row.margin > 0).length * 2;
    const boundary = batches.some(row => row.margin === 0);
    find('.outcome b').textContent = '완료 · 두 개씩 ' + complete +
      '개 / 미리 준비 ' + (surge.margin > 0 ? 10 : 0) + '개';
    let detail = '회수 전까지 끝내려면 대체 Pod가 ' + (120 - session - delay - hook) + '초보다 빨리 준비돼야 합니다. ';
    if (surge.margin > 0) detail += '지금은 ' + surge.margin + '초가 남습니다.';
    if (surge.margin < 0) detail += '지금은 ' + -surge.margin + '초가 부족합니다.';
    if (surge.margin === 0 || boundary) detail += ' 회수 시각과 동시에 끝나는 요청은 여유가 없어 완료 수에서 뺐습니다.';
    find('.outcome span').textContent = detail;
  }

  function storage(used) {
    return Math.min(used, 500) * 0.08 + Math.max(0, used - 500) * 0.06;
  }

  function renderCost() {
    const capacity = Number(find('[data-capacity][aria-pressed="true"]').dataset.capacity);
    const usedInput = find('#used');
    usedInput.max = capacity;
    const used = usedInput.valueAsNumber;
    const days = find('#days').valueAsNumber;
    const peak = Math.min(used + 512, capacity);
    const storageCost = (storage(used) * (30 - days) + storage(peak) * days) / 30;
    const performance = 3000 * 0.005 + 125 * 0.06;
    const fixed = capacity * 0.08;
    const adaptive = storageCost + performance;
    const scale = Math.max(fixed, adaptive);
    const savings = fixed - adaptive;
    find('output[for="used"]').value = number(used) + ' GiB';
    find('output[for="days"]').value = days + '일';
    find('.peak').textContent = days === 0
      ? '30일 내내 평소 저장량을 사용합니다. 작업일을 늘리면 임시 파일이 추가됩니다.'
      : '작업일 ' + days + '일 동안 ' + number(peak) + ' GiB 사용 (최대 512 GiB 추가, 할당량 이내)';
    if (days && peak === capacity && used + 512 > capacity) {
      find('.peak').textContent = '빈 공간이 부족해 임시 파일 512 GiB 중 ' +
        number(peak - used) + ' GiB만 저장한 금액입니다.';
    }
    find('.capacity i').style.width = (100 * used / capacity) + '%';
    find('.taken').textContent = '평소 사용 ' + number(used) + ' GiB';
    find('.free').textContent = '빈 공간 ' + number(capacity - used) + ' GiB';
    find('.gp3-price').textContent = money(fixed);
    find('.gp3a-price').textContent = money(adaptive);
    find('.fixed').style.width = (100 * fixed / scale) + '%';
    find('.data-cost').style.width = (100 * storageCost / scale) + '%';
    find('.fee').style.width = (100 * performance / scale) + '%';
    find('.data-price').textContent = money(storageCost);
    find('.outcome b').textContent = Math.abs(savings) < 0.005
      ? '두 방식의 월 요금이 같습니다.'
      : (savings > 0 ? 'gp3a' : 'gp3') + '가 월 ' + money(Math.abs(savings)) + ' 저렴합니다.';
    const crossover = 500 + (fixed - performance - 500 * 0.08) / 0.06;
    find('.outcome span').textContent = crossover > capacity
      ? '이 단가에서는 2 TiB를 모두 써도 gp3a의 구간 할인이 성능 요금보다 큽니다.'
      : '1 TiB를 할당하고 한 달 내내 같은 양을 쓰면 ' + Math.ceil(crossover) +
        ' GiB부터 gp3가 저렴합니다. 성능 요금이 절약한 저장 비용보다 커지기 때문입니다.';
  }

  const draw = lab.id === 'spot-lab' ? renderSpot : renderCost;
  lab.addEventListener('input', draw);
  lab.querySelectorAll('button').forEach(button => {
    button.addEventListener('click', () => {
      const capacity = button.dataset.capacity || button.dataset.presetCapacity;
      if (capacity) {
        lab.querySelectorAll('[data-capacity]').forEach(option => {
          option.setAttribute('aria-pressed', String(option.dataset.capacity === capacity));
        });
        find('#used').max = capacity;
      }
      for (const input of lab.querySelectorAll('input')) {
        const value = button.dataset[input.id];
        if (value !== undefined) input.value = value;
      }
      draw();
    });
  });
  draw();
  find('.interactive').hidden = false;
})();
