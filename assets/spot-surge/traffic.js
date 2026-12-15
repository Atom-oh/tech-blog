(() => {
  const lab = document.querySelector('#traffic-lab');
  const find = selector => lab.querySelector(selector);
  const slider = find('input');
  const originalGoal = 20;
  const stages = [
    {
      label: '평상시', main: 20, reserve: 0, goal: 0,
      observe: '원본 20개 확인', command: 'PDB 10% · 2개 허용',
      action: '원본 20개가 주문을 받습니다.',
      detail: '컨트롤러는 원본 목표 수를 읽습니다. 임시 앱은 아직 한 개도 실행하지 않습니다.'
    },
    {
      label: '회수 경고', main: 10, risk: 10, reserve: 0, goal: 10,
      observe: 'SQS 경고 3건', command: 'cordon · 0 → 10개',
      action: '서버 3대에 신규 배치를 막고 임시 목표를 10개로 올립니다.',
      detail: '목표 20 − 안전한 원본 10 = 부족분 10. 새 Pod 배치를 막아도 이미 떠 있는 주황색 Pod는 계속 주문을 받습니다.'
    },
    {
      label: '9개 준비', main: 10, risk: 10, reserve: 9, goal: 10,
      observe: '임시 9 / 10', command: '퇴출 대기',
      action: '회수 후 남는 Pod는 19개입니다. 퇴출을 기다립니다.',
      detail: '정상 원본 10 + 임시 9 = 19. 준비가 끝난 임시 Pod 9개는 지금도 새 주문을 받을 수 있습니다.'
    },
    {
      label: '10개 준비', main: 10, risk: 10, reserve: 10, goal: 10,
      observe: 'PDB 10% → 최소 18개', command: '퇴출 요청 10개',
      action: '회수 후에도 20개가 남습니다. 퇴출을 요청합니다.',
      detail: '원본 전용 10%로는 2개만 가능합니다. 두 그룹을 포함하도록 변경한 뒤 30 − 18 = 12개가 허용되면 그중 10개를 요청합니다.'
    },
    {
      label: '퇴출 반영', main: 10, reserve: 10, goal: 10, draining: 10,
      observe: '대상 모두 종료 중', command: 'PDB 10% 복원',
      action: '기존 연결은 그대로 두고 새 주문만 다른 Pod로 보냅니다.',
      detail: 'Envoy 갱신과 종료 신호 전달은 병렬입니다. 그림은 둘 다 반영된 순간입니다. 원본 ReplicaSet은 10개를 새로 만듭니다.'
    },
    {
      label: '원본 복구 중', main: 16, reserve: 10, goal: 10,
      observe: '원본 16 / 20', command: '임시 10개 유지',
      action: '원본이 아직 4개 부족해 임시 10개를 유지합니다.',
      detail: '기존 긴 요청이 끝나고 새 원본 6개가 준비된 예시입니다. 원본 복구와 긴 요청 처리는 겹칠 수 있습니다.'
    },
    {
      label: '원본 복구', main: 20, reserve: 10, goal: 10,
      observe: '원본 20 / 20', command: '임시 축소 결정',
      action: '정상 원본 20개를 확인했습니다. 임시 목표를 0으로 내릴 차례입니다.',
      detail: '회수 대상은 사라졌고 원본만으로 충분합니다. 컨트롤러는 web-surge의 목표 수만 변경합니다.'
    },
    {
      label: '정상 복귀', main: 20, reserve: 0, goal: 0,
      observe: '회수 대상 없음', command: '임시 10 → 0개',
      action: '새 주문은 다시 원본 20개로 갑니다.',
      detail: '임시 Pod가 모두 종료됐습니다. 고객이 쓰는 주소와 VirtualService 경로는 처음과 같습니다.'
    }
  ];

  let destinations;
  let requestIndex;

  function drawGroup(selector, goal, ready, risk = 0) {
    const group = find(selector);
    const slots = group.querySelector('.slots');
    slots.replaceChildren();
    const available = [];
    const exposed = [];
    for (let i = 0; i < goal; i++) {
      const square = document.createElement('i');
      slots.append(square);
      if (i < ready) {
        square.className = 'available';
        available.push(square);
      } else if (i < ready + risk) {
        square.className = 'exposed';
        exposed.push(square);
      }
    }
    group.querySelector('[data-count]').textContent = '새 요청 가능 ' + (ready + risk) + '개';
    group.classList.toggle('inactive', ready + risk === 0);
    return { available, exposed };
  }

  function render() {
    const index = slider.valueAsNumber;
    const stage = stages[index];
    const label = (index + 1) + ' / ' + stages.length + ' · ' + stage.label;
    find('[data-stage]').textContent = label;
    slider.setAttribute('aria-valuetext', label);
    find('[data-back]').disabled = index === 0;
    find('[data-next]').textContent = index === stages.length - 1 ? '처음 ↺' : '다음 →';
    find('[data-action]').textContent = stage.action;
    find('[data-observe]').textContent = stage.observe;
    find('[data-command]').textContent = stage.command;
    find('[data-explanation]').textContent = stage.detail;
    find('[data-goal]').textContent = stage.goal;
    const main = drawGroup('[data-main]', originalGoal, stage.main, stage.risk);
    const surge = drawGroup('[data-surge]', stage.goal, stage.reserve);
    destinations = [
      { name: '원본 · 회수 예정', pods: main.exposed },
      { name: '임시', pods: surge.available },
      { name: '원본', pods: main.available }
    ].filter(group => group.pods.length);
    const count = destinations.reduce((sum, group) => sum + group.pods.length, 0);
    find('[data-total]').textContent = '새 요청 가능 ' + count + '개';
    const sessions = find('[data-sessions]');
    sessions.hidden = !stage.draining;
    if (stage.draining) {
      sessions.textContent = '종료 중인 원본 ' + stage.draining + '개 · 기존 요청만 50초 더 처리';
    }
    find('.response').textContent = '새 요청을 보내면 선택한 Pod에 테두리가 생깁니다.';
    requestIndex = 0;
  }

  find('[data-send]').addEventListener('click', () => {
    const group = destinations[requestIndex % destinations.length];
    const position = Math.floor(requestIndex / destinations.length) % group.pods.length;
    const pod = group.pods[position];
    find('.picked')?.classList.remove('picked');
    pod.classList.add('picked');
    const number = Array.from(pod.parentElement.children).indexOf(pod) + 1;
    requestIndex++;
    find('.response').textContent = '주문 ' + requestIndex + ' → 게이트웨이 → ' +
      group.name + ' Pod ' + number + '번';
  });
  find('[data-back]').addEventListener('click', () => {
    slider.stepDown();
    render();
  });
  find('[data-next]').addEventListener('click', () => {
    slider.value = (slider.valueAsNumber + 1) % stages.length;
    render();
  });
  slider.addEventListener('input', render);
  render();
  find('.walkthrough').hidden = false;
})();
