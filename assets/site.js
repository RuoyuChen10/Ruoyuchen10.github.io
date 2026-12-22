(() => {
  const $ = selector => document.querySelector(selector)
  const all = selector => [...document.querySelectorAll(selector)]
  const expand = (button, value) => button.setAttribute('aria-expanded', value)

  const theme = $('.theme')
  const root = document.documentElement
  async function refreshCitations(badge) {
    const response = await fetch(badge.dataset.stats)
    if (!response.ok) return
    const { scholar_id, citedby, updated } = await response.json()
    const profile = new URL(badge.closest('a').href).searchParams.get('user')
    if (scholar_id !== profile || !Number.isSafeInteger(citedby) || citedby < 0) return
    // The crawler writes datetime.now() in UTC on GitHub Actions.
    const timestamp = Date.parse(String(updated).replace(' ', 'T').split('.')[0] + 'Z')
    if (!(timestamp > Date.parse(badge.dataset.asOf))) return
    const label = `Google Scholar Citations: ${citedby}`
    if (label === badge.alt) return
    const live = new Image()
    live.src = `https://img.shields.io/badge/Google%20Scholar%20Citations-${citedby}-4285F4?labelColor=555&logo=googlescholar&logoColor=white`
    await live.decode()
    badge.src = live.src
    badge.alt = label
  }
  const badge = $('.citation img[data-stats]')
  if (badge && location.protocol !== 'file:') {
    refreshCitations(badge).catch(() => {
      // Keep the verified snapshot if the stats branch or Shields is unavailable.
    })
  }
  theme.setAttribute('aria-pressed', root.dataset.theme === 'dark')
  theme.addEventListener('click', () => {
    const dark = root.dataset.theme !== 'dark'
    if (dark) root.dataset.theme = 'dark'
    else delete root.dataset.theme
    theme.setAttribute('aria-pressed', dark)
    try { localStorage.setItem('rc-appearance', dark ? 'dark' : 'light') } catch {}
  })

  const nav = $('#nav')
  const menu = $('.hamburger')
  const header = $('.header')
  // Only the compact navigation bar covers the top of the reading area.
  const topInset = () => menu.offsetWidth ? header.offsetHeight : 0
  const profiles = $('.profiles')
  const dropdown = profiles.querySelector('.popup')
  function placeProfiles() {
    if (!profiles.open) return
    const trigger = profiles.querySelector('summary').getBoundingClientRect()
    const above = trigger.top - topInset() - 18
    const below = window.innerHeight - trigger.bottom - 18
    const openAbove = below < dropdown.scrollHeight + 2 && above > below
    profiles.toggleAttribute('data-above', openAbove)
    dropdown.style.setProperty('--available', Math.max(72, openAbove ? above : below) + 'px')
  }
  profiles.addEventListener('toggle', placeProfiles)
  window.addEventListener('resize', placeProfiles)

  function setMenu(open) {
    nav.classList.toggle('open', open)
    expand(menu, open)
  }
  menu.addEventListener('click', () => setMenu(!nav.classList.contains('open')))
  document.addEventListener('click', event => {
    if (!menu.contains(event.target)) setMenu(false)
    if (!profiles.contains(event.target)) profiles.open = false
  })
  document.addEventListener('focusin', event => {
    if (!event.target.closest('#nav,.hamburger')) setMenu(false)
    if (!profiles.contains(event.target)) profiles.open = false
  })

  const news = $('.all-news')
  const older = all('#news-list li').slice(3)
  function setNews(open) {
    older.forEach(item => { item.hidden = !open })
    news.querySelector('span').textContent = open ? 'Show less' : 'View all news'
    expand(news, open)
  }
  setNews(false)
  news.addEventListener('click', () => setNews(news.getAttribute('aria-expanded') !== 'true'))

  const search = $('.search-btn')
  const box = $('#search-box')
  const query = $('#query')
  const choices = all('.choices button')
  const normalize = text => text.toLowerCase().replaceAll('t-pami', 'tpami')
  const papers = all('.paper').map(paper => ({
    paper,
    text: normalize([paper.dataset.key, paper.querySelector('.authors .leader')?.title, ...[...paper.querySelectorAll('.meta span,h3,.authors,.extra p')]
      .map(node => node.textContent)].join(' '))
  }))
  let filter = 'selected'
  let previous = filter
  function showPapers(type) {
    filter = type
    choices.forEach(button => button.setAttribute('aria-pressed', button.dataset.type === type))
    const terms = normalize(query.value).trim().split(/\s+/)
    let count = 0
    for (const {paper, text} of papers) {
      paper.hidden = (type !== 'all' && paper.dataset.kind !== type) || !terms.every(word => text.includes(word))
      if (!paper.hidden) count++
    }
    $('#matches').textContent = count + (count === 1 ? ' paper' : ' papers')
    $('#empty').hidden = count > 0
    for (const key of all('.legend [data-marker]')) {
      key.hidden = !$('.paper:not([hidden]) .authors .' + key.dataset.marker)
    }
    $('.legend').hidden = !$('.legend [data-marker]:not([hidden])')
  }
  function setSearch(open) {
    if (open) previous = filter
    query.value = ''
    box.hidden = !open
    expand(search, open)
    search.title = open ? 'Close search' : 'Search publications'
    search.setAttribute('aria-label', search.title)
    showPapers(open ? 'all' : previous)
    if (open) query.focus({preventScroll: true})
  }
  choices.forEach(button => button.addEventListener('click', () => showPapers(button.dataset.type)))
  search.addEventListener('click', () => setSearch(box.hidden))
  query.addEventListener('input', () => showPapers(filter))
  $('.reset').addEventListener('click', () => {
    query.value = ''
    showPapers('all')
    query.focus()
  })
  for (const button of all('.more-paper')) {
    const panel = document.getElementById(button.getAttribute('aria-controls'))
    button.addEventListener('click', () => {
      panel.hidden = !panel.hidden
      expand(button, !panel.hidden)
    })
  }

  const viewer = $('#viewer')
  const figure = viewer.querySelector('img')
  for (const thumb of all('.thumb')) {
    thumb.addEventListener('click', event => {
      if (!viewer.showModal || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
      event.preventDefault()
      $('#caption').textContent = thumb.closest('article').querySelector('h3').textContent
      figure.src = thumb.href
      viewer.showModal()
    })
  }
  viewer.addEventListener('click', event => {
    if (event.target === viewer || event.target.closest('button')) viewer.close()
  })
  viewer.addEventListener('close', () => figure.removeAttribute('src'))
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || viewer.open) return
    if (profiles.open) {
      profiles.open = false
      profiles.querySelector('summary').focus()
    } else if (nav.classList.contains('open')) {
      setMenu(false)
      menu.focus()
    } else if (!box.hidden) {
      event.preventDefault()
      setSearch(false)
      search.focus({preventScroll: true})
    }
  })

  const links = all('#nav a')
  const sections = links.map(a => $(a.hash))
  const publications = $('.publications')
  function applyAnchor(hash) {
    if (hash !== '#-collaboration-papers' && hash !== '#-selected-publications') return
    if (!box.hidden) setSearch(false)
    showPapers(hash === '#-collaboration-papers' ? 'collaboration' : 'selected')
  }
  // Re-select even when the fragment is unchanged and no hashchange event fires.
  nav.addEventListener('click', event => {
    if (event.target.closest('a')) applyAnchor(event.target.closest('a').hash)
  })
  function highlight() {
    const anchorTop = parseFloat(getComputedStyle(root).scrollPaddingTop) || topInset()
    const offset = anchorTop + 42
    let current = 0
    for (let i = 1; i < sections.length; i++) {
      if (sections[i].getBoundingClientRect().top <= offset) current = i
    }
    if (scrollY + innerHeight >= root.scrollHeight - 2) {
      // Short sections near the footer may share the same final scroll position.
      const requested = links.findIndex(a => a.hash === location.hash)
      current = requested >= 0 && sections[requested].getBoundingClientRect().top >= anchorTop - 2
        ? requested : links.length - 1
    }
    links.forEach((a, i) => {
      if (i === current) a.setAttribute('aria-current', 'location')
      else a.removeAttribute('aria-current')
    })
  }
  function followAnchor() {
    applyAnchor(location.hash)
    if (location.hash === '#-collaboration-papers') publications.scrollIntoView()
    highlight()
  }
  followAnchor()
  window.addEventListener('hashchange', followAnchor)
  window.addEventListener('load', followAnchor)
  window.addEventListener('scroll', highlight, {passive: true})
  window.addEventListener('resize', highlight)
})()
