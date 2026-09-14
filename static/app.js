const statusEl = document.getElementById('status');
const gamesEl = document.getElementById('games');
const form = document.getElementById('week-form');
const weekInput = document.getElementById('week-input');
const yearInput = document.getElementById('year-input');
const backtestForm = document.getElementById('backtest-form');
const backtestYearInput = document.getElementById('backtest-year');
const backtestResult = document.getElementById('backtest-result');

function fmtBreakdown(b, meetings) {
  let h2h = 'n/a';
  if (meetings > 0) {
    h2h = `${b.h2h.toFixed(2)} (${meetings} mtg${meetings === 1 ? '' : 's'})`;
  }
  return {
    line1: `strength ${b.season.toFixed(2)} · recent ${b.recent.toFixed(2)} · h2h ${h2h}`,
    line2: `margin ${b.margin.toFixed(2)} · offense ${b.offense.toFixed(2)} · defense ${b.defense.toFixed(2)} · SOS ${b.sos.toFixed(2)}`
  };
}

function renderGame(g) {
  const row = document.createElement('div');
  row.className = 'game-row';
  const homeWins = g.predicted_winner === 'home';
  let resultTag = '';
  if (g.completed && g.actual_winner) {
    if (g.actual_winner === 'tie') {
      resultTag = `<span class="result-tag">Final: tie ${g.actual_home_score}-${g.actual_away_score}</span>`;
    } else {
      let cls = 'wrong';
      let label = 'Call missed';
      if (g.correct) {
        cls = 'correct';
        label = 'Call held';
      }
      resultTag = `<span class="result-tag ${cls}">${label} · Final ${g.actual_away_score}-${g.actual_home_score}</span>`;
    }
  } else if (g.status) {
    resultTag = `<span class="result-tag">${g.status}</span>`;
  }

  const awayBreakdown = fmtBreakdown(g.breakdown.away, g.h2h_meetings_used);
  const homeBreakdown = fmtBreakdown(g.breakdown.home, g.h2h_meetings_used);

  row.innerHTML = `
    <div class="game-top">
      <div class="team away ${!homeWins ? 'winner' : ''}">
        <div class="team-name">${g.away_name}</div>
        <div class="team-record">${g.away_record}</div>
      </div>
      <div class="vs-block">
        <div class="prob-bar">
          <div class="prob-bar-side away ${!homeWins ? 'winner' : ''}" style="width:${g.away_win_prob}%"></div>
          <div class="prob-bar-side home ${homeWins ? 'winner' : ''}" style="width:${g.home_win_prob}%"></div>
        </div>
        <div class="prob-labels">
          <span>${g.away_win_prob}%</span>
          <span class="at-symbol">at</span>
          <span>${g.home_win_prob}%</span>
        </div>
      </div>
      <div class="team home ${homeWins ? 'winner' : ''}">
        <div class="team-name">${g.home_name}</div>
        <div class="team-record">${g.home_record}</div>
      </div>
    </div>
    <div class="game-meta">
      <div class="breakdown away-breakdown">
        <div class="breakdown-team"><span class="side-label">Away</span><span class="breakdown-name">${g.away_name}</span></div>
        <div class="breakdown-stats">
          <span>${awayBreakdown.line1}</span>
          <span>${awayBreakdown.line2}</span>
          <span>${g.previous_season} record ${g.away_previous_record}</span>
        </div>
      </div>
      ${resultTag}
      <div class="breakdown home-breakdown">
        <div class="breakdown-team"><span class="side-label">Home</span><span class="breakdown-name">${g.home_name}</span></div>
        <div class="breakdown-stats">
          <span>${homeBreakdown.line1}</span>
          <span>${homeBreakdown.line2}</span>
          <span>${g.previous_season} record ${g.home_previous_record}</span>
        </div>
      </div>
    </div>
  `;
  return row;
}

async function loadWeek(week, year) {
  statusEl.classList.remove('error');
  statusEl.textContent = 'Loading…';
  gamesEl.innerHTML = '';
  const params = new URLSearchParams();
  if (week) params.set('week', week);
  if (year) params.set('year', year);
  try {
    const res = await fetch(`/api/predictions?${params.toString()}`);
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.error || 'Request failed');
    }
    if (!data.games || data.games.length === 0) {
      statusEl.textContent = 'No games found for that week.';
      return;
    }
    statusEl.textContent = `${data.year ?? ''} Week ${data.week ?? ''} — ${data.games.length} games`;
    data.games.forEach(g => gamesEl.appendChild(renderGame(g)));
  } catch (err) {
    statusEl.classList.add('error');
    statusEl.textContent = `Couldn't load predictions: ${err.message}.`;
  }
}

function renderBacktest(data) {
  if (!data.games) {
    backtestResult.innerHTML = '<p>No completed games were found for that season.</p>';
    return;
  }
  const weekRows = data.weeks.map(item => `<span>W${item.week}: ${item.correct}/${item.games} (${item.accuracy_pct}%)</span>`).join('');
  backtestResult.innerHTML = `
    <div class="backtest-stats">
      <div><strong>${data.accuracy_pct}%</strong><span>pick accuracy</span></div>
      <div><strong>${data.correct}/${data.games}</strong><span>games correct</span></div>
      <div><strong>${data.brier_score}</strong><span>Brier score</span></div>
      <div><strong>${data.average_confidence_pct}%</strong><span>avg confidence</span></div>
    </div>
    <div class="backtest-weeks">${weekRows}</div>
    <p class="backtest-note">This replays ${data.year} one week at a time and hides each week's results until after the prediction is made. Lower Brier score is better.</p>
  `;
}

async function runBacktest(year) {
  backtestResult.classList.remove('error');
  backtestResult.innerHTML = '<p>Running backtest… The first run can take a little longer while old weeks are cached.</p>';
  try {
    const res = await fetch(`/api/backtest?year=${encodeURIComponent(year)}`);
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.error || 'Backtest failed');
    }
    renderBacktest(data);
  } catch (err) {
    backtestResult.classList.add('error');
    backtestResult.innerHTML = `<p>Backtest failed: ${err.message}</p>`;
  }
}

form.addEventListener('submit', e => {
  e.preventDefault();
  loadWeek(weekInput.value || null, yearInput.value || null);
});

backtestForm.addEventListener('submit', e => {
  e.preventDefault();
  runBacktest(backtestYearInput.value);
});

loadWeek(null, null);
