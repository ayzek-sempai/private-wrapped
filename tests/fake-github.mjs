// A tiny fake of the parts of the GitHub API that web/collect.js uses.
export function fakeGitHub() {
  const calls = [];
  const sha = c => c.repeat(40);
  const day = n => `2026-01-${String(n).padStart(2, '0')}T10:00:00Z`;
  const fetch = async (url, init) => {
    calls.push({ url, init });
    const u = new URL(url);
    const json = (o, status = 200) => ({ ok: status < 400, status, headers: new Map(), json: async () => o, text: async () => JSON.stringify(o) });
    if (u.origin !== 'https://api.github.com') throw new TypeError('blocked: ' + url);
    if (u.pathname === '/user') return json({ login: 'octo', name: 'Octo Cat' });
    if (u.pathname === '/search/commits') {
      const total = 3;
      return json({ total_count: total, items: u.searchParams.get('per_page') === '1' ? [] : [
        { sha: sha('a'), repository: { full_name: 'octo/a' }, commit: { author: { date: day(2) }, message: 'feat(x): hi' }, parents: [{}] },
        { sha: sha('a'), repository: { full_name: 'octo/a' }, commit: { author: { date: day(2) }, message: 'dup' }, parents: [{}] },
        { sha: sha('b'), repository: { full_name: 'acme/b' }, commit: { author: { date: day(3) }, message: 'fix: y' }, parents: [{}, {}] },
      ] });
    }
    if (u.pathname === '/search/issues') {
      const q = u.searchParams.get('q');
      if (q.startsWith('reviewed-by:')) return json({ total_count: 4, items: [] });
      return json({ total_count: 1, items: u.searchParams.get('per_page') === '1' ? [] : [
        { number: 7, repository_url: 'https://api.github.com/repos/octo/a', created_at: day(4), state: 'closed', title: 'T', pull_request: { merged_at: day(5) } }] });
    }
    if (u.pathname === '/repos/octo/a') return json({ private: true, language: 'Go', stargazers_count: 2, fork: false });
    if (u.pathname === '/repos/acme/b') return json({ private: true, language: 'Rust', stargazers_count: 0, fork: false });
    if (u.pathname.endsWith('/languages')) return json({ Go: 10, Shell: 2 });
    if (u.pathname === '/graphql') {
      const body = JSON.parse(init.body);
      if (body.query.includes('additions')) return json({ data: { r0: { c0: { additions: 3, deletions: 1 } }, r1: { c0: { additions: 9, deletions: 9 } } } });
      if (body.query.includes('contributionYears')) return json({ data: { user: { contributionsCollection: { contributionYears: [2025, 2026],
        contributionCalendar: { weeks: [{ contributionDays: [{ date: '2026-01-02', contributionCount: 3 }, { date: '2025-12-31', contributionCount: 1 }] }] } } } } });
      return json({ data: { user: { y2025: { contributionCalendar: { totalContributions: 40 } }, y2026: { contributionCalendar: { totalContributions: 7 } } } } });
    }
    if (u.pathname === '/user/repos') return json([{ created_at: '2026-01-09T00:00:00Z', fork: false, private: true }, { created_at: '2024-01-09T00:00:00Z' }]);
    return json({ message: 'Not Found' }, 404);
  };
  return { fetch, calls };
}

