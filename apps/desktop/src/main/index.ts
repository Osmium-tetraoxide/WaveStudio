import { app, BrowserWindow, clipboard, dialog, ipcMain, shell } from 'electron'
import { ChildProcess, spawn } from 'child_process'
import crypto from 'crypto'
import fs from 'fs'
import http from 'http'
import net from 'net'
import path from 'path'

interface ConnectionInfo {
  port: number
  token: string
  baseUrl: string
  wsUrl: string
  mcpUrl: string
  ready: boolean
  error?: string
}

let mainWindow: BrowserWindow | null = null
let sidecarProc: ChildProcess | null = null
let connectionInfo: ConnectionInfo = {
  port: 18765,
  token: '',
  baseUrl: 'http://127.0.0.1:18765',
  wsUrl: 'ws://127.0.0.1:18765/ws',
  mcpUrl: 'http://127.0.0.1:18765/mcp',
  ready: false
}

const gotSingleLock = app.requestSingleInstanceLock()
if (!gotSingleLock) {
  app.quit()
}

function getDevProjectRoot(): string {
  return path.resolve(__dirname, '../../../..')
}

function getDevPythonExecutable(): string {
  const root = getDevProjectRoot()
  const venvPy = path.join(root, '.venv', 'Scripts', 'python.exe')
  if (fs.existsSync(venvPy)) return venvPy
  return 'python'
}

function pickAvailablePort(preferred = 18765): Promise<number> {
  return new Promise((resolve) => {
    const tester = net.createServer()
    tester.once('error', () => {
      const fallback = net.createServer()
      fallback.listen(0, '127.0.0.1', () => {
        const addr = fallback.address()
        const port = typeof addr === 'object' && addr ? addr.port : 18765
        fallback.close(() => resolve(port))
      })
    })
    tester.listen(preferred, '127.0.0.1', () => {
      tester.close(() => resolve(preferred))
    })
  })
}

function checkHealthOnce(port: number, token: string): Promise<boolean> {
  return new Promise((resolve) => {
    const req = http.get(
      {
        hostname: '127.0.0.1',
        port,
        path: '/api/v1/health',
        headers: { Authorization: `Bearer ${token}` },
        timeout: 1500
      },
      (res) => {
        res.resume()
        resolve(res.statusCode === 200)
      }
    )
    req.on('error', () => resolve(false))
    req.on('timeout', () => {
      req.destroy()
      resolve(false)
    })
  })
}

async function waitForSidecar(port: number, token: string, maxWaitMs = 25000): Promise<boolean> {
  const start = Date.now()
  while (Date.now() - start < maxWaitMs) {
    if (sidecarProc === null || sidecarProc.exitCode !== null) return false
    const ok = await checkHealthOnce(port, token)
    if (ok) return true
    await new Promise((r) => setTimeout(r, 300))
  }
  return false
}

function stopSidecar(): void {
  if (!sidecarProc || sidecarProc.exitCode !== null) return
  try {
    sidecarProc.kill('SIGTERM')
  } catch {
    // Python Job Object + parent-PID watchdog guarantee zero orphans
  }
  sidecarProc = null
}

async function startSidecar(): Promise<void> {
  const port = await pickAvailablePort(18765)
  const token = crypto.randomBytes(32).toString('hex')
  const userDataDir = app.getPath('userData')
  fs.mkdirSync(userDataDir, { recursive: true })

  connectionInfo = {
    port,
    token,
    baseUrl: `http://127.0.0.1:${port}`,
    wsUrl: `ws://127.0.0.1:${port}/ws?token=${encodeURIComponent(token)}`,
    mcpUrl: `http://127.0.0.1:${port}/mcp`,
    ready: false
  }

  let stderrTail = ''
  if (app.isPackaged) {
    const backendDir = path.join(process.resourcesPath, 'backend')
    const backendExe = path.join(backendDir, 'wavestudio-backend.exe')
    sidecarProc = spawn(
      backendExe,
      ['--host', '127.0.0.1', '--port', String(port), '--parent-pid', String(process.pid)],
      {
        cwd: backendDir,
        windowsHide: true,
        stdio: ['ignore', 'pipe', 'pipe'],
        env: {
          ...process.env,
          WAVESTUDIO_TOKEN: token,
          WAVESTUDIO_CONFIG_PATH: path.join(userDataDir, 'config.json'),
          WAVESTUDIO_RUNS_DIR: path.join(userDataDir, 'runs'),
          PYTHONUNBUFFERED: '1'
        }
      }
    )
  } else {
    const projectRoot = getDevProjectRoot()
    const pythonExe = getDevPythonExecutable()
    sidecarProc = spawn(
      pythonExe,
      ['-m', 'backend.main', '--host', '127.0.0.1', '--port', String(port), '--parent-pid', String(process.pid)],
      {
        cwd: projectRoot,
        windowsHide: true,
        stdio: ['ignore', 'pipe', 'pipe'],
        env: {
          ...process.env,
          WAVESTUDIO_TOKEN: token,
          PYTHONUNBUFFERED: '1'
        }
      }
    )
  }

  sidecarProc.stderr?.on('data', (chunk: Buffer) => {
    stderrTail = (stderrTail + chunk.toString('utf-8')).slice(-2000)
  })
  sidecarProc.on('exit', (code) => {
    if (!connectionInfo.ready) {
      connectionInfo.error = `Sidecar exited prematurely (code=${code}): ${stderrTail}`
    }
  })

  const ok = await waitForSidecar(port, token, 25000)
  if (ok) {
    connectionInfo.ready = true
  } else if (!connectionInfo.error) {
    connectionInfo.error = `Timed out waiting for WaveStudio backend on 127.0.0.1:${port}. ${stderrTail}`
  }
}

function registerIpcHandlers(): void {
  ipcMain.handle('wavestudio:getConnectionInfo', () => connectionInfo)

  ipcMain.handle('wavestudio:openFileDialog', async (_evt, filters?: Electron.FileFilter[]) => {
    const res = await dialog.showOpenDialog(mainWindow!, {
      properties: ['openFile'],
      filters: filters ?? [
        { name: 'Quantum Files', extensions: ['chk', 'fch', 'fchk', 'wfx', 'wfn', 'molden', 'mwfn', 'out', 'log', 'cub', 'cube', 'mwproj'] },
        { name: 'All Files', extensions: ['*'] }
      ]
    })
    return res.canceled || res.filePaths.length === 0 ? null : res.filePaths[0]
  })

  ipcMain.handle('wavestudio:openMultipleFilesDialog', async (_evt, filters?: Electron.FileFilter[]) => {
    const res = await dialog.showOpenDialog(mainWindow!, {
      properties: ['openFile', 'multiSelections'],
      filters: filters ?? [
        { name: 'Quantum Wavefunctions', extensions: ['chk', 'fch', 'fchk', 'wfx', 'wfn', 'molden', 'mwfn'] },
        { name: 'All Files', extensions: ['*'] }
      ]
    })
    return res.canceled ? [] : res.filePaths
  })

  ipcMain.handle('wavestudio:openDirectoryDialog', async () => {
    const res = await dialog.showOpenDialog(mainWindow!, {
      properties: ['openDirectory']
    })
    return res.canceled || res.filePaths.length === 0 ? null : res.filePaths[0]
  })

  ipcMain.handle('wavestudio:saveFileDialog', async (_evt, defaultName: string, filters?: Electron.FileFilter[]) => {
    const res = await dialog.showSaveDialog(mainWindow!, {
      defaultPath: defaultName,
      filters: filters ?? [{ name: 'All Files', extensions: ['*'] }]
    })
    return res.canceled || !res.filePath ? null : res.filePath
  })

  ipcMain.handle(
    'wavestudio:saveCopyDialog',
    async (_evt, srcPath: string, defaultName: string, filters?: Electron.FileFilter[]) => {
      if (!srcPath || !fs.existsSync(srcPath) || !fs.statSync(srcPath).isFile()) {
        return null
      }
      const res = await dialog.showSaveDialog(mainWindow!, {
        defaultPath: defaultName,
        filters: filters ?? [{ name: 'All Files', extensions: ['*'] }]
      })
      if (res.canceled || !res.filePath) return null
      fs.copyFileSync(srcPath, res.filePath)
      return res.filePath
    }
  )

  ipcMain.handle('wavestudio:openPathInExplorer', async (_evt, targetPath: string) => {
    if (!targetPath) return false
    if (fs.existsSync(targetPath)) {
      const stat = fs.statSync(targetPath)
      if (stat.isDirectory()) {
        await shell.openPath(targetPath)
      } else {
        shell.showItemInFolder(targetPath)
      }
      return true
    }
    return false
  })

  ipcMain.handle('wavestudio:copyText', (_evt, text: string) => {
    clipboard.writeText(text)
    return true
  })
}

function createWindow(): void {
  mainWindow = new BrowserWindow({
    width: 1480,
    height: 920,
    minWidth: 1120,
    minHeight: 700,
    backgroundColor: '#0E1117',
    icon: app.isPackaged
      ? path.join(process.resourcesPath, 'icon.png')
      : path.join(__dirname, '../../build/icon.png'),
    title: 'WaveStudio — Quantum Chemistry Visualization Workstation',
    webPreferences: {
      preload: path.join(__dirname, '../preload/index.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false
    }
  })

  mainWindow.removeMenu()

  if (process.env['ELECTRON_RENDERER_URL']) {
    mainWindow.loadURL(process.env['ELECTRON_RENDERER_URL'])
  } else {
    mainWindow.loadFile(path.join(__dirname, '../renderer/index.html'))
  }

  mainWindow.on('closed', () => {
    mainWindow = null
  })
}

app.on('second-instance', () => {
  if (mainWindow) {
    if (mainWindow.isMinimized()) mainWindow.restore()
    mainWindow.focus()
  }
})

app.whenReady().then(async () => {
  registerIpcHandlers()
  await startSidecar()
  createWindow()
})

app.on('before-quit', () => {
  stopSidecar()
})

app.on('window-all-closed', () => {
  stopSidecar()
  if (process.platform !== 'darwin') {
    app.quit()
  }
})
