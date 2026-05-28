import { useEditor, EditorContent } from '@tiptap/react'
import StarterKit from '@tiptap/starter-kit'
import { useEffect } from 'react'
import './FinalReportView.css'

export default function FinalReportView({ initialHtml, onHtmlChange, onBack }) {
  const editor = useEditor({
    extensions: [StarterKit],
    content: initialHtml,
    onUpdate({ editor: e }) {
      onHtmlChange(e.getHTML())
    },
  })

  useEffect(() => {
    if (editor && initialHtml && editor.getHTML() !== initialHtml) {
      editor.commands.setContent(initialHtml, false)
    }
  }, [editor, initialHtml])

  const handleExportPdf = () => window.print()

  return (
    <div className="final-report-view">
      {/* Toolbar */}
      <div className="final-report-toolbar no-print">
        <button
          type="button"
          className={`toolbar-btn${editor?.isActive('bold') ? ' is-active' : ''}`}
          onClick={() => editor?.chain().focus().toggleBold().run()}
          title="粗體"
        >
          <strong>B</strong>
        </button>
        <button
          type="button"
          className={`toolbar-btn${editor?.isActive('italic') ? ' is-active' : ''}`}
          onClick={() => editor?.chain().focus().toggleItalic().run()}
          title="斜體"
        >
          <em>I</em>
        </button>

        <span className="toolbar-divider" />

        <button
          type="button"
          className={`toolbar-btn${editor?.isActive('heading', { level: 1 }) ? ' is-active' : ''}`}
          onClick={() => editor?.chain().focus().toggleHeading({ level: 1 }).run()}
          title="標題 1"
        >
          H1
        </button>
        <button
          type="button"
          className={`toolbar-btn${editor?.isActive('heading', { level: 2 }) ? ' is-active' : ''}`}
          onClick={() => editor?.chain().focus().toggleHeading({ level: 2 }).run()}
          title="標題 2"
        >
          H2
        </button>

        <span className="toolbar-divider" />

        <button
          type="button"
          className={`toolbar-btn${editor?.isActive('bulletList') ? ' is-active' : ''}`}
          onClick={() => editor?.chain().focus().toggleBulletList().run()}
          title="無序清單"
        >
          ≡
        </button>
        <button
          type="button"
          className={`toolbar-btn${editor?.isActive('orderedList') ? ' is-active' : ''}`}
          onClick={() => editor?.chain().focus().toggleOrderedList().run()}
          title="有序清單"
        >
          1≡
        </button>

        <span className="toolbar-divider" />

        <button
          type="button"
          className="toolbar-btn"
          onClick={() => editor?.chain().focus().undo().run()}
          disabled={!editor?.can().undo()}
          title="復原"
        >
          ↩
        </button>
        <button
          type="button"
          className="toolbar-btn"
          onClick={() => editor?.chain().focus().redo().run()}
          disabled={!editor?.can().redo()}
          title="取消復原"
        >
          ↪
        </button>
      </div>

      {/* A4 editor canvas */}
      <div className="final-report-canvas">
        <div className="final-report-page">
          <EditorContent editor={editor} />
        </div>
      </div>

      {/* Print-only area — mirrors editor content for clean PDF output */}
      <div
        className="print-area"
        dangerouslySetInnerHTML={{ __html: editor?.getHTML() ?? initialHtml }}
      />

      {/* Action bar */}
      <div className="final-report-actions no-print">
        <button type="button" className="btn btn--secondary" onClick={onBack}>
          返回
        </button>
        <button type="button" className="btn btn--primary" onClick={handleExportPdf}>
          匯出 PDF
        </button>
      </div>
    </div>
  )
}
