import { contextBridge, ipcRenderer, webUtils } from 'electron'

const api = {
  getConnectionInfo: () => ipcRenderer.invoke('wavestudio:getConnectionInfo'),
  openFileDialog: (filters?: Array<{ name: string; extensions: string[] }>) =>
    ipcRenderer.invoke('wavestudio:openFileDialog', filters),
  openMultipleFilesDialog: (filters?: Array<{ name: string; extensions: string[] }>) =>
    ipcRenderer.invoke('wavestudio:openMultipleFilesDialog', filters),
  openDirectoryDialog: () => ipcRenderer.invoke('wavestudio:openDirectoryDialog'),
  saveFileDialog: (defaultName: string, filters?: Array<{ name: string; extensions: string[] }>) =>
    ipcRenderer.invoke('wavestudio:saveFileDialog', defaultName, filters),
  saveCopyDialog: (
    srcPath: string,
    defaultName: string,
    filters?: Array<{ name: string; extensions: string[] }>
  ) => ipcRenderer.invoke('wavestudio:saveCopyDialog', srcPath, defaultName, filters),
  openPathInExplorer: (targetPath: string) => ipcRenderer.invoke('wavestudio:openPathInExplorer', targetPath),
  copyText: (text: string) => ipcRenderer.invoke('wavestudio:copyText', text),
  getPathForFile: (file: File): string => {
    try {
      return webUtils.getPathForFile(file)
    } catch {
      return ''
    }
  }
}

contextBridge.exposeInMainWorld('wavestudio', api)
