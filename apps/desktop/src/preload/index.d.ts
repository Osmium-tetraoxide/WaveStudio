export interface ConnectionInfo {
  port: number
  token: string
  baseUrl: string
  wsUrl: string
  mcpUrl: string
  ready: boolean
  error?: string
}

export interface WaveStudioBridge {
  getConnectionInfo: () => Promise<ConnectionInfo>
  openFileDialog: (filters?: Array<{ name: string; extensions: string[] }>) => Promise<string | null>
  openMultipleFilesDialog: (filters?: Array<{ name: string; extensions: string[] }>) => Promise<string[]>
  openDirectoryDialog: () => Promise<string | null>
  saveFileDialog: (
    defaultName: string,
    filters?: Array<{ name: string; extensions: string[] }>
  ) => Promise<string | null>
  saveCopyDialog: (
    srcPath: string,
    defaultName: string,
    filters?: Array<{ name: string; extensions: string[] }>
  ) => Promise<string | null>
  openPathInExplorer: (targetPath: string) => Promise<boolean>
  copyText: (text: string) => Promise<boolean>
  getPathForFile: (file: File) => string
}

declare global {
  interface Window {
    wavestudio?: WaveStudioBridge
  }
}

export {}
