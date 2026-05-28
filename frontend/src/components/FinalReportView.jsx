import { useEditor, EditorContent } from '@tiptap/react'
import StarterKit from '@tiptap/starter-kit'
import Underline from '@tiptap/extension-underline'
import Link from '@tiptap/extension-link'
import Image from '@tiptap/extension-image'
import TextAlign from '@tiptap/extension-text-align'
import { useEffect } from 'react'
import './FinalReportView.css'

// ── Reusable toolbar button ────────────────────────────────────────────────

function ToolbarBtn({ active, onClick, title, children, disabled }) {
  return (
    <button
      type="button"
      className={`toolbar-btn${active ? ' is-active' : ''}`}
      onClick={onClick}
      title={title}
      disabled={disabled}
    >
      {children}
    </button>
  )
}

// ── Main component ─────────────────────────────────────────────────────────

export default function FinalReportView({ initialHtml, onHtmlChange, onBack }) {
  const editor = useEditor({
    extensions: [
      StarterKit,
      Underline,
      Link.configure({ openOnClick: false }),
      Image,
      TextAlign.configure({ types: ['heading', 'paragraph'] }),
    ],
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

  const handleSetLink = () => {
    const prev = editor?.getAttributes('link').href ?? ''
    const url = window.prompt('輸入連結網址（留空可移除連結）', prev)
    if (url === null) return
    if (url === '') {
      editor?.chain().focus().unsetLink().run()
    } else {
      editor?.chain().focus().setLink({ href: url }).run()
    }
  }

  const handleInsertImage = () => {
    const url = window.prompt('輸入圖片網址')
    if (url) editor?.chain().focus().setImage({ src: url }).run()
  }

  return (
    <div className="final-report-view">
      {/* ── Toolbar ─────────────────────────────────────────────────────── */}
      <div className="final-report-toolbar no-print">

        {/* Link */}
        <ToolbarBtn active={editor?.isActive('link')} onClick={handleSetLink} title="插入連結">
          🔗
        </ToolbarBtn>

        <span className="toolbar-divider" />

        {/* Text formatting */}
        <ToolbarBtn active={editor?.isActive('bold')} onClick={() => editor?.chain().focus().toggleBold().run()} title="粗體">
          <strong>B</strong>
        </ToolbarBtn>
        <ToolbarBtn active={editor?.isActive('italic')} onClick={() => editor?.chain().focus().toggleItalic().run()} title="斜體">
          <em>I</em>
        </ToolbarBtn>
        <ToolbarBtn active={editor?.isActive('underline')} onClick={() => editor?.chain().focus().toggleUnderline().run()} title="底線">
          <span className="u-icon">U</span>
        </ToolbarBtn>
        <ToolbarBtn active={editor?.isActive('strike')} onClick={() => editor?.chain().focus().toggleStrike().run()} title="刪除線">
          <span className="s-icon">S</span>
        </ToolbarBtn>

        <span className="toolbar-divider" />

        {/* Headings */}
        <ToolbarBtn active={editor?.isActive('heading', { level: 1 })} onClick={() => editor?.chain().focus().toggleHeading({ level: 1 }).run()} title="標題 1">
          H<sub>1</sub>
        </ToolbarBtn>
        <ToolbarBtn active={editor?.isActive('heading', { level: 2 })} onClick={() => editor?.chain().focus().toggleHeading({ level: 2 }).run()} title="標題 2">
          H<sub>2</sub>
        </ToolbarBtn>
        <ToolbarBtn active={editor?.isActive('heading', { level: 3 })} onClick={() => editor?.chain().focus().toggleHeading({ level: 3 }).run()} title="標題 3">
          H<sub>3</sub>
        </ToolbarBtn>

        <span className="toolbar-divider" />

        {/* Lists */}
        <ToolbarBtn active={editor?.isActive('bulletList')} onClick={() => editor?.chain().focus().toggleBulletList().run()} title="無序清單">
          ≡
        </ToolbarBtn>
        <ToolbarBtn active={editor?.isActive('orderedList')} onClick={() => editor?.chain().focus().toggleOrderedList().run()} title="有序清單">
          1≡
        </ToolbarBtn>

        <span className="toolbar-divider" />

        {/* Blockquote / Image */}
        <ToolbarBtn active={editor?.isActive('blockquote')} onClick={() => editor?.chain().focus().toggleBlockquote().run()} title="引用">
          ❝
        </ToolbarBtn>
        <ToolbarBtn active={false} onClick={handleInsertImage} title="插入圖片">
          🖼
        </ToolbarBtn>

        <span className="toolbar-divider" />

        {/* Text alignment */}
        <ToolbarBtn active={editor?.isActive({ textAlign: 'left' })} onClick={() => editor?.chain().focus().setTextAlign('left').run()} title="靠左對齊">
          靠左
        </ToolbarBtn>
        <ToolbarBtn active={editor?.isActive({ textAlign: 'center' })} onClick={() => editor?.chain().focus().setTextAlign('center').run()} title="置中對齊">
          置中
        </ToolbarBtn>
        <ToolbarBtn active={editor?.isActive({ textAlign: 'right' })} onClick={() => editor?.chain().focus().setTextAlign('right').run()} title="靠右對齊">
          靠右
        </ToolbarBtn>

        <span className="toolbar-divider" />

        {/* Undo / Redo */}
        <ToolbarBtn active={false} disabled={!editor?.can().undo()} onClick={() => editor?.chain().focus().undo().run()} title="復原">
          ↩
        </ToolbarBtn>
        <ToolbarBtn active={false} disabled={!editor?.can().redo()} onClick={() => editor?.chain().focus().redo().run()} title="取消復原">
          ↪
        </ToolbarBtn>

      </div>

      {/* ── A4 editor canvas ─────────────────────────────────────────────── */}
      <div className="final-report-canvas">
        <div className="final-report-page">
          <EditorContent editor={editor} />
        </div>
      </div>

      {/* ── Print-only area (mirrors editor content for clean PDF output) ── */}
      <div
        className="print-area"
        dangerouslySetInnerHTML={{ __html: editor?.getHTML() ?? initialHtml }}
      />

      {/* ── Action bar ───────────────────────────────────────────────────── */}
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
