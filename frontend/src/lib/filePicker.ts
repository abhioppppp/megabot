interface FilePickerOptions {
  accept: string
  multiple: boolean
}

export function openFilePicker({ accept, multiple }: FilePickerOptions, onFiles: (files: File[]) => void): void {
  const input = document.createElement('input')
  input.type = 'file'
  input.accept = accept
  input.multiple = multiple
  input.addEventListener(
    'change',
    () => {
      const files = Array.from(input.files ?? [])
      if (files.length > 0) {
        onFiles(files)
      }
    },
    { once: true },
  )
  input.click()
}
