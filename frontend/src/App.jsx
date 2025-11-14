import { useState, useEffect, useCallback, useMemo } from 'react'
import { Routes, Route, Navigate, useNavigate } from 'react-router-dom'
import Plot from 'react-plotly.js'
import './App.css'

const computeApiBase = () => {
  const envBase = (import.meta.env.VITE_API_BASE_URL || '').trim()
  if (envBase) {
    return envBase.replace(/\/$/, '')
  }
  if (typeof window !== 'undefined' && window.location) {
    const origin = window.location.origin.replace(/\/$/, '')
    return `${origin}/api`
  }
  return '/api'
}

const API_BASE = computeApiBase()

function App() {
  // Auth state
  const [token, setToken] = useState('')
  const [authChecked, setAuthChecked] = useState(false)
  const [authMode, setAuthMode] = useState('login') // 'login' | 'register'
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [loginEmailMissing, setLoginEmailMissing] = useState(false)
  const [loginPasswordMissing, setLoginPasswordMissing] = useState(false)
  const [firstName, setFirstName] = useState('')
  const [lastName, setLastName] = useState('')
  const navigate = useNavigate()

  // Model UI state
  const [nIter, setNIter] = useState(500)
  const [eps, setEps] = useState(0.00022)
  const [datasetName, setDatasetName] = useState('mnist')
  const [limit, setLimit] = useState('200') // default to 200; user can change or clear for all points
  const [dataLoading, setDataLoading] = useState(false)
  const [error, setError] = useState('')
  const [centroids, setCentroids] = useState([])
  const [assignments, setAssignments] = useState([])
  const [loss, setLoss] = useState(null)
  const [X, setX] = useState([])
  const [paramsSet, setParamsSet] = useState(false)
  const [isTrained, setIsTrained] = useState(false)
  const [overlay, setOverlay] = useState('')
  const [trainController, setTrainController] = useState(null)
  const [showInteractOverlay, setShowInteractOverlay] = useState(false)
  const [isDashboardOpen, setIsDashboardOpen] = useState(false); // Closed by default; toggled by menu icon
  

  useEffect(() => {
    const saved = localStorage.getItem('auth_token')
    if (!saved || saved === 'null' || saved === 'undefined') {
      setAuthChecked(true)
      navigate('/login', { replace: true })
      return
    }
    // Validate saved token before using it to avoid immediate 401/UI flip
    fetch(`${API_BASE}/users/me`, {
      headers: { Authorization: `Bearer ${saved}` }
    })
      .then(async (res) => {
        if (res.ok) {
          setToken(saved)
          navigate('/app', { replace: true })
        } else {
          localStorage.removeItem('auth_token')
          navigate('/login', { replace: true })
        }
      })
      .catch(() => {
        try { localStorage.removeItem('auth_token') } catch {}
        navigate('/login', { replace: true })
      })
      .finally(() => setAuthChecked(true))
  }, [])

  // Profile UI removed; no automatic profile fetch

  const authHeaders = token ? { Authorization: `Bearer ${token}` } : {}

  // Auth actions
  const doRegister = async () => {
    setError('')
    try {
      if (!firstName || !lastName) {
        throw new Error('Please provide name and surname to register')
      }
      const res = await fetch(`${API_BASE}/auth/register`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password, name: firstName, surname: lastName })
      })
      const body = await res.json().catch(() => ({}))
      if (!res.ok) throw new Error(body.detail || 'Registration failed')
      // Switch to login screen and clear password field
      setPassword('')
      setAuthMode('login')
    } catch (e) {
      setError(e.message)
    }
  }

  const doLogin = async () => {
    setError('')
    setLoginEmailMissing(false)
    setLoginPasswordMissing(false)
    try {
      // Quick client-side check for missing credentials
      const emailEmpty = !String(email).trim()
      const passwordEmpty = !String(password).trim()
      if (emailEmpty || passwordEmpty) {
        setLoginEmailMissing(emailEmpty)
        setLoginPasswordMissing(passwordEmpty)
        setError('Please enter your email and password')
        return
      }
      // FastAPI Users expects form-encoded username/password
      const form = new URLSearchParams()
      form.set('username', email)
      form.set('password', password)
      const res = await fetch(`${API_BASE}/auth/jwt/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: form.toString()
      })
      const body = await res.json().catch(() => ({}))
      // If credentials were provided but the server rejects them, show a friendly message
      if (res.status === 400 || res.status === 401) {
        setError('Incorrect email or password')
        return
      }
      if (!res.ok) throw new Error(body.detail || 'Login failed')
      const t = body.access_token || body.token || ''
      if (!t) throw new Error('No access_token in response')
      localStorage.setItem('auth_token', t)
      setToken(t)
      navigate('/app', { replace: true })
    } catch (e) {
      setError(e.message)
    }
  }

  const logout = () => {
    localStorage.removeItem('auth_token')
    setToken('')
    navigate('/login', { replace: true })
  }

  // Model actions
  const paramsValid = useMemo(() => {
    const epsOk = typeof eps === 'number' && eps >= 0 && eps <= 1
    const itersOk = Number.isFinite(nIter) && nIter > 0
    const dsOk = String(datasetName || '').trim().length > 0
    // limit is optional; if provided, must be a positive integer
    const limitProvided = String(limit).trim() !== ''
    const parsedLimit = Number(limit)
    const limitOk = !limitProvided || (Number.isFinite(parsedLimit) && parsedLimit > 0)
    return epsOk && itersOk && dsOk && limitOk
  }, [eps, nIter, limit, datasetName])

  const setParams = async () => {
    setError('')
    try {
      if (!paramsValid) throw new Error('Please fill parameters correctly (eps in [0,1], iterations > 0, and if Number of Points is set it must be > 0).')
      const url = new URL(`${API_BASE}/models/interact/set_params`)
      url.searchParams.set('n_iter', nIter)
      url.searchParams.set('eps', eps)
      url.searchParams.set('dataset_name', datasetName)
      if (String(limit).trim() !== '') {
        const parsedLimit = Number(limit)
        if (Number.isFinite(parsedLimit) && parsedLimit > 0) {
          url.searchParams.set('limit', parsedLimit)
        }
      }
      const res = await fetch(url, { method: 'POST', headers: authHeaders })
      const body = await res.json().catch(() => ({}))
      if (res.status === 401) {
        logout()
        throw new Error('Your session has expired. Please log in again.')
      }
      if (!res.ok) throw new Error(body.detail || 'Failed to set params')
      setParamsSet(true)
      setIsTrained(false)
  setShowInteractOverlay(false)
      // clear existing plot if any when resetting params
      setCentroids([])
      setAssignments([])
      setLoss(null)
      setX([])
    } catch (e) {
      setError(e.message)
      setParamsSet(false)
    }
  }

  const train = async () => {
    setError('')
    try {
      setOverlay('Training...')
      const controller = new AbortController()
      setTrainController(controller)
      const params = new URLSearchParams()
      params.set('include_X', 'true')
      if (String(limit).trim() !== '') {
        const parsedLimit = Number(limit)
        if (Number.isFinite(parsedLimit) && parsedLimit > 0) {
          params.set('x_limit', String(parsedLimit))
        }
      }
      const res = await fetch(`${API_BASE}/models/interact/train?${params.toString()}`, {
        method: 'POST',
        headers: authHeaders,
        signal: controller.signal
      })
      const body = await res.json().catch(() => ({}))
      if (res.status === 401) {
        logout()
        throw new Error('Your session has expired. Please log in again.')
      }
      if (!res.ok) throw new Error(body.detail || 'Failed to train')
      setIsTrained(Boolean(body.is_trained))
      // set plot data directly from train response so deletion works immediately
      setCentroids(body.del_eff_centroids || [])
      setAssignments(body.del_eff_assignments || [])
      setLoss(body.del_eff_loss)
      setX(body.X || [])
  // show the interact overlay button on the graph
  setShowInteractOverlay(true)
    } catch (e) {
      // Swallow aborts silently
      if (e?.name !== 'AbortError') {
        setError(e.message)
      }
    } finally {
      setOverlay('')
      setTrainController(null)
    }
  }

  const fetchData = useCallback(async () => {
    setDataLoading(true)
    setError('')
    try {
      const url = new URL(`${API_BASE}/models/interact/del-eff-data`)
      url.searchParams.set('include_X', 'true')
      if (String(limit).trim() !== '') {
        const parsedLimit = Number(limit)
        if (Number.isFinite(parsedLimit) && parsedLimit > 0) {
          url.searchParams.set('x_limit', parsedLimit)
        }
      }
      const res = await fetch(url, { headers: authHeaders })
      const body = await res.json().catch(() => ({}))
      if (res.status === 401) {
        logout()
        throw new Error('Your session has expired. Please log in again.')
      }
      if (!res.ok) throw new Error(body.detail || 'Failed to fetch data')
      setCentroids(body.del_eff_centroids || [])
      setAssignments(body.del_eff_assignments || [])
      setLoss(body.del_eff_loss)
      setX(body.X || [])
    } catch (e) {
      setError(e.message)
    } finally {
      setDataLoading(false)
    }
  }, [authHeaders, limit])

  const deleteClick = async (coords) => {
    setError('')
    try {
      const params = new URLSearchParams()
      params.set('include_X', 'true')
      if (String(limit).trim() !== '') {
        const parsedLimit = Number(limit)
        if (Number.isFinite(parsedLimit) && parsedLimit > 0) {
          params.set('x_limit', String(parsedLimit))
        }
      }
      const res = await fetch(`${API_BASE}/models/interact/delete-click?${params.toString()}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders },
        body: JSON.stringify({ coords })
      })
      const body = await res.json().catch(() => ({}))
      if (res.status === 401) {
        logout()
        throw new Error('Your session has expired. Please log in again.')
      }
      if (!res.ok) throw new Error(body.detail || 'Delete failed')
      setCentroids(body.del_eff_centroids || [])
      setAssignments(body.del_eff_assignments || [])
      setLoss(body.del_eff_loss)
      setX(body.X || [])
    } catch (e) {
      setError(e.message)
    }
  }

  const deleteByIndex = async (index) => {
    setError('')
    try {
      const params = new URLSearchParams()
      params.set('include_X', 'true')
      if (String(limit).trim() !== '') {
        const parsedLimit = Number(limit)
        if (Number.isFinite(parsedLimit) && parsedLimit > 0) {
          params.set('x_limit', String(parsedLimit))
        }
      }
      const res = await fetch(`${API_BASE}/models/interact/delete-click?${params.toString()}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders },
        body: JSON.stringify({ index })
      })
      const body = await res.json().catch(() => ({}))
      if (res.status === 401) {
        logout()
        throw new Error('Your session has expired. Please log in again.')
      }
      if (!res.ok) throw new Error(body.detail || 'Delete failed')
      setCentroids(body.del_eff_centroids || [])
      setAssignments(body.del_eff_assignments || [])
      setLoss(body.del_eff_loss)
      setX(body.X || [])
    } catch (e) {
      setError(e.message)
    }
  }

  const restartModel = async () => {
    setError('')
    setDataLoading(true)
    try {
      setOverlay('Restarting...')
      // clear plot to show placeholder during restart
      setCentroids([])
      setAssignments([])
      setLoss(null)
      setX([])
      setIsTrained(false)
      // reset backend model and clear saved params so user must set parameters again
      const r1 = await fetch(`${API_BASE}/models/interact/reset?reuse_params=false`, { method: 'POST', headers: authHeaders })
      const b1 = await r1.json().catch(() => ({}))
      if (r1.status === 401) {
        logout()
        throw new Error('Your session has expired. Please log in again.')
      }
      if (!r1.ok) throw new Error(b1.detail || 'Failed to reset model')
      // clear client-side parameter set flag so UI returns to initial setup
      setParamsSet(false)
  setShowInteractOverlay(false)
    } catch (e) {
      setError(e.message)
    } finally {
      setDataLoading(false)
      setOverlay('')
    }
  }

  const pointTrace = {
    x: X.map(r => r[0]),
    y: X.map(r => r[1]),
    z: X.map(r => r[2]),
    mode: 'markers',
    type: 'scatter3d',
    marker: { size: 3, color: assignments, colorscale: 'Viridis' },
    name: 'Data Point'
  }

  const centroidTrace = {
    x: centroids.map(c => c[0]),
    y: centroids.map(c => c[1]),
    z: centroids.map(c => c[2]),
    mode: 'markers',
    type: 'scatter3d',
    marker: { size: 8, color: 'red' },
    name: 'Centroid'
  }

  const toggleDashboard = () => {
    setIsDashboardOpen(!isDashboardOpen);
  };

  // Profile editing removed

  // Clear any visible error message whenever any button in the UI is clicked
  const handleGlobalButtonClick = (e) => {
    try {
      const t = e.target
      if (t && typeof t.closest === 'function' && t.closest('button')) {
        setError('')
      }
    } catch {}
  }

  const AuthView = (
    <div className="auth-container" onClick={handleGlobalButtonClick}>
      <h2>{authMode === 'login' ? 'Login' : 'Register'}</h2>
      {error && <p className="auth-error">{error}</p>}
      <div className="auth-form">
        <label>Email
          <input
            type="email"
            value={email}
            onChange={e => {
              setEmail(e.target.value)
              if (loginEmailMissing && String(e.target.value).trim()) setLoginEmailMissing(false)
            }}
            className={authMode === 'login' && loginEmailMissing ? 'input-invalid' : ''}
          />
        </label>
        <label>Password
          <input
            type="password"
            value={password}
            onChange={e => {
              setPassword(e.target.value)
              if (loginPasswordMissing && String(e.target.value).trim()) setLoginPasswordMissing(false)
            }}
            className={authMode === 'login' && loginPasswordMissing ? 'input-invalid' : ''}
          />
        </label>
        {authMode === 'register' && (
          <>
            <label>Name
              <input type="text" value={firstName} onChange={e => setFirstName(e.target.value)} />
            </label>
            <label>Surname
              <input type="text" value={lastName} onChange={e => setLastName(e.target.value)} />
            </label>
          </>
        )}
        <button className="auth-button" onClick={authMode === 'login' ? doLogin : doRegister}>
          {authMode === 'login' ? 'Login' : 'Register'}
        </button>
      </div>
      <div className="auth-toggle">
        <button onClick={() => setAuthMode(authMode === 'login' ? 'register' : 'login')}>
          {authMode === 'login' ? 'Need an account? Register' : 'Have an account? Login'}
        </button>
      </div>
    </div>
  )

  const ModelView = (
    <div style={{ padding: '1rem', fontFamily: 'sans-serif' }} onClick={handleGlobalButtonClick}>
      <div className="topbar">
        <button
          onClick={(e) => {
            toggleDashboard();
            try { e.currentTarget.blur(); } catch {}
          }}
          className={`menu-icon ${isDashboardOpen ? 'open' : 'closed'}`}
        >
          ☰
        </button>
        <h2>EPS-KMeans</h2>
      </div>
      {isDashboardOpen && (
        <div className="dashboard-backdrop" onClick={toggleDashboard} />
      )}
  <div className={`sliding-dashboard ${isDashboardOpen ? 'open' : 'closed'}`}>
    <div className="dashboard-row">
      <h3>Dashboard</h3>
      <p>This model uses EPS-KMeans for clustering data interactively. Adjust parameters and train the model to visualize results.</p>
    </div>
  <div className="dashboard-footer">
    <button onClick={logout}>Logout</button>
  </div>
</div>
      {error && <p style={{ color: 'red' }}>{error}</p>}
      {isTrained ? (
        <>
          <div className="plot-row">
            <div className="plot-wrap">
              <Plot
                data={[pointTrace, centroidTrace]}
                layout={{
                  title: 'Points & Centroids',
                  scene: { aspectmode: 'cube' },
                  margin: { l: 0, r: 0, t: 36, b: 0 },
                  autosize: true,
                  showlegend: !showInteractOverlay
                }}
                onClick={evt => {
                  // Prevent clicks while overlay is visible or during loading/overlay operations
                  if (dataLoading || overlay || showInteractOverlay) return
                  if (evt && evt.points && evt.points.length > 0) {
                    const p = evt.points[0]
                    // If click is on the point trace (index 0), prefer deleting by exact index
                    if (typeof p.curveNumber === 'number' && p.curveNumber === 0 && typeof p.pointIndex === 'number') {
                      // call delete by index for precise deletion
                      deleteByIndex(p.pointIndex)
                    } else if (p.x != null && p.y != null && p.z != null) {
                      // Fallback: delete nearest to clicked coordinates (e.g., if clicking on centroid trace)
                      deleteClick([p.x, p.y, p.z])
                    }
                  }
                }}
                config={{ responsive: true, staticPlot: showInteractOverlay }}
                useResizeHandler={true}
                style={{ width: '100%', height: '100%' }}
              />
              {showInteractOverlay && (
                <div className="interact-overlay">
                  <button className={`btn btn-train`} onClick={() => setShowInteractOverlay(false)}>
                    Interact
                  </button>
                </div>
              )}
            </div>
          </div>
          <div className="loss-row">
            <strong>Loss:</strong> {loss == null ? '—' : loss}
          </div>
        </>
      ) : null}
      <div className="controls-row">
        {isTrained || (X && X.length > 0) ? (
          <div className="params-panel">
            <div className="params-list">
              <div className="params-item">Iterations: {nIter}</div>
              <div className="params-item">Epsilon: {eps}</div>
              <div className="params-item">Dataset: {datasetName}</div>
              <div className="params-item">Points: {String(limit).trim() === '' ? 'All' : limit}</div>
            </div>
            <div style={{ display: 'flex', gap: '0.5rem' }}>
              <button className={`btn btn-restart`} onClick={restartModel} disabled={dataLoading || !!overlay}>
                Reset Model
              </button>
            </div>
          </div>
        ) : (
          <div className="form-grid">
            <div className={`form-control ${!(Number.isFinite(nIter) && nIter > 0) ? 'invalid' : ''}`}>
              <label>
                Iterations
                <span className="info-wrap" aria-label="Iterations info">
                  <span className="info-icon">i</span>
                  <span className="tooltip">Number of optimization steps to run. Higher values may improve convergence but take longer.</span>
                </span>
              </label>
              <input type="number" min={1} step={1} inputMode="numeric" pattern="[0-9]*" value={nIter} onChange={e => setNIter(Number(e.target.value))} />
              <small className="hint">Positive integer</small>
            </div>
            <div className={`form-control ${!(typeof eps === 'number' && eps >= 0 && eps <= 1) ? 'invalid' : ''}`}>
              <label className="epsilon-label">
                ε
                <span className="info-wrap" aria-label="Epsilon info">
                  <span className="info-icon">i</span>
                  <span className="tooltip">Convergence threshold (0 to 1). Training stops when changes fall below ε.</span>
                </span>
              </label>
              <div className="range-row">
                <span className="range-end">0</span>
                <input className="range-small" type="range" min={0} max={1} step={0.00001} value={eps} onChange={e => setEps(Number(e.target.value))} />
                <span className="range-end">1</span>
                <span className="range-value">{typeof eps === 'number' ? eps.toFixed(3) : eps}</span>
              </div>
            </div>
            <div className={`form-control ${!(String(datasetName || '').trim().length > 0) ? 'invalid' : ''}`}>
              <label>
                Dataset
                <span className="info-wrap" aria-label="Dataset info">
                  <span className="info-icon">i</span>
                  <span className="tooltip">Select which dataset to use for training and visualization.</span>
                </span>
              </label>
              <select value={datasetName} onChange={e => setDatasetName(e.target.value)}>
                <option value="celeba">celeba</option>
                <option value="covtype">covtype</option>
                <option value="mnist">mnist</option>
              </select>
            </div>
            <div className={`form-control ${(() => { const t=String(limit).trim(); if (t==='') return false; const n=Number(t); return !(Number.isFinite(n) && n>0) })() ? 'invalid' : ''}`}>
              <label>
                Number of Points
                <span className="info-wrap" aria-label="Number of Points info">
                  <span className="info-icon">i</span>
                  <span className="tooltip">Limit how many data points are loaded to speed up training and plotting. Leave blank to use all points.</span>
                </span>
              </label>
              <input
                type="number"
                min={1}
                step={1}
                inputMode="numeric"
                pattern="[0-9]*"
                placeholder="All points"
                value={limit}
                onChange={e => setLimit(e.target.value)}
              />
            </div>
          </div>
        )}
      </div>
      {!isTrained && (
        <div className="buttons-row">
          {/* Set Parameters button: styled same as 'Show User Profile' */}
          {!paramsSet && (
            <button className={`btn btn-secondary`} onClick={setParams} disabled={!paramsValid || dataLoading || !!overlay}>
              Set Parameters
            </button>
          )}
{paramsSet && !isTrained && (
  <button className={`btn btn-train`} onClick={train} disabled={!paramsValid || dataLoading || !!overlay}>
    Train Model
  </button>
)}
        </div>
      )}
      {overlay && (
        <div className="overlay">
          <div className="panel">
            <div style={{ marginBottom: trainController ? '0.5rem' : 0 }}>{overlay}</div>
            {trainController && (
              <button
                className="btn"
                onClick={() => {
                  try { trainController.abort() } catch {}
                  setTrainController(null)
                  setOverlay('')
                }}
              >
                Cancel
              </button>
            )}
          </div>
        </div>
      )}
      {X && X.length > 0 && (
        <div className="footnote">
          <small>Click a point to delete it (nearest-point logic). The plot and metrics update automatically.</small>
        </div>
      )}
    </div>
  )

  return (
    <Routes>
      <Route path="/login" element={AuthView} />
      <Route
        path="/app"
        element={token ? ModelView : <Navigate to="/login" replace />}
      />
      <Route path="*" element={<Navigate to={token ? '/app' : '/login'} replace />} />
    </Routes>
  )
}

export default App
