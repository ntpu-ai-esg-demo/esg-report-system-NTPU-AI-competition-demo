import { useEditor, EditorContent, NodeViewWrapper, ReactNodeViewRenderer } from '@tiptap/react'
import StarterKit from '@tiptap/starter-kit'
import Underline from '@tiptap/extension-underline'
import Link from '@tiptap/extension-link'
import Image from '@tiptap/extension-image'
import TextAlign from '@tiptap/extension-text-align'
import { TextStyle } from '@tiptap/extension-text-style'
import { Color } from '@tiptap/extension-color'
import { useEffect, useRef, useState } from 'react'
import './FinalReportView.css'

// ── Resizable image node view ──────────────────────────────────────────────

function ResizableImageView({ node, updateAttributes, selected }) {
  const imgRef = useRef(null)
  const [resizingWidth, setResizingWidth] = useState(null)

  const startResize = (e, direction) => {
    e.preventDefault()
    e.stopPropagation()

    const startX = e.clientX
    const startWidth = imgRef.current?.offsetWidth ?? 200
    let latestWidth = startWidth

    const onMove = (ev) => {
      const sign = direction === 'right' ? 1 : -1
      latestWidth = Math.max(50, startWidth + sign * (ev.clientX - startX))
      setResizingWidth(latestWidth)
    }

    const onUp = () => {
      updateAttributes({ width: `${Math.round(latestWidth)}px` })
      setResizingWidth(null)
      document.removeEventListener('mousemove', onMove)
      document.removeEventListener('mouseup', onUp)
    }

    document.addEventListener('mousemove', onMove)
    document.addEventListener('mouseup', onUp)
  }

  const displayWidth = resizingWidth != null
    ? `${resizingWidth}px`
    : (node.attrs.width ?? undefined)

  return (
    <NodeViewWrapper className="resizable-image-wrapper">
      <img
        ref={imgRef}
        src={node.attrs.src}
        alt={node.attrs.alt ?? ''}
        title={node.attrs.title ?? undefined}
        style={{ width: displayWidth, maxWidth: '100%', height: 'auto', display: 'block' }}
        draggable={false}
      />
      {selected && (
        <>
          <span className="img-resize-handle img-resize-handle--nw" onMouseDown={e => startResize(e, 'left')} />
          <span className="img-resize-handle img-resize-handle--ne" onMouseDown={e => startResize(e, 'right')} />
          <span className="img-resize-handle img-resize-handle--sw" onMouseDown={e => startResize(e, 'left')} />
          <span className="img-resize-handle img-resize-handle--se" onMouseDown={e => startResize(e, 'right')} />
        </>
      )}
    </NodeViewWrapper>
  )
}

// ── Resizable image extension ──────────────────────────────────────────────

const ResizableImage = Image.extend({
  addAttributes() {
    return {
      ...this.parent?.(),
      width: {
        default: null,
        parseHTML: el => el.style.width || el.getAttribute('width') || null,
        renderHTML: attrs => (attrs.width
          ? { style: `width: ${attrs.width}; max-width: 100%; height: auto` }
          : {}
        ),
      },
    }
  },
  addNodeView() {
    return ReactNodeViewRenderer(ResizableImageView)
  },
})

// ── Toolbar button ─────────────────────────────────────────────────────────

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

// ── Alignment SVG icons ────────────────────────────────────────────────────

function IconAlignLeft() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
      <rect x="1" y="2"  width="14" height="2"/>
      <rect x="1" y="6"  width="8"  height="2"/>
      <rect x="1" y="10" width="14" height="2"/>
      <rect x="1" y="14" width="8"  height="2"/>
    </svg>
  )
}
function IconAlignCenter() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
      <rect x="1" y="2"  width="14" height="2"/>
      <rect x="4" y="6"  width="8"  height="2"/>
      <rect x="1" y="10" width="14" height="2"/>
      <rect x="4" y="14" width="8"  height="2"/>
    </svg>
  )
}
function IconAlignRight() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
      <rect x="1" y="2"  width="14" height="2"/>
      <rect x="7" y="6"  width="8"  height="2"/>
      <rect x="1" y="10" width="14" height="2"/>
      <rect x="7" y="14" width="8"  height="2"/>
    </svg>
  )
}

// ── Alignment dropdown ─────────────────────────────────────────────────────

function AlignDropdown({ editor }) {
  const [open, setOpen] = useState(false)

  const currentAlign =
    editor?.isActive({ textAlign: 'center' }) ? 'center' :
    editor?.isActive({ textAlign: 'right' })  ? 'right'  : 'left'

  const CurrentIcon =
    currentAlign === 'center' ? IconAlignCenter :
    currentAlign === 'right'  ? IconAlignRight  : IconAlignLeft

  const setAlign = (align) => {
    editor?.chain().focus().setTextAlign(align).run()
    setOpen(false)
  }

  return (
    <div className="align-dropdown">
      <button
        type="button"
        className={`toolbar-btn${open ? ' is-active' : ''}`}
        title="文字對齊"
        onClick={() => setOpen(v => !v)}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
      >
        <CurrentIcon />
      </button>
      {open && (
        <div className="align-menu">
          <button type="button" className={`toolbar-btn${currentAlign === 'left'   ? ' is-active' : ''}`} title="靠左對齊" onMouseDown={e => { e.preventDefault(); setAlign('left')   }}><IconAlignLeft   /></button>
          <button type="button" className={`toolbar-btn${currentAlign === 'center' ? ' is-active' : ''}`} title="置中對齊" onMouseDown={e => { e.preventDefault(); setAlign('center') }}><IconAlignCenter /></button>
          <button type="button" className={`toolbar-btn${currentAlign === 'right'  ? ' is-active' : ''}`} title="靠右對齊" onMouseDown={e => { e.preventDefault(); setAlign('right')  }}><IconAlignRight  /></button>
        </div>
      )}
    </div>
  )
}

// ── Main component ─────────────────────────────────────────────────────────

export default function FinalReportView({ initialHtml, onHtmlChange, onBack, onReset }) {
  const imageInputRef = useRef(null)
  const [isPrinting, setIsPrinting] = useState(false)

  const editor = useEditor({
    extensions: [
      StarterKit,
      Underline,
      TextStyle,
      Color,
      Link.configure({ openOnClick: false }),
      ResizableImage,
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

  const handleExportPdf = () => {
    setIsPrinting(true)
    requestAnimationFrame(() => {
      setTimeout(() => {
        window.print()
        setIsPrinting(false)
      }, 50)
    })
  }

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
    imageInputRef.current?.click()
  }

  const handleImageFileChange = (e) => {
    const file = e.target.files?.[0]
    if (!file) return
    const reader = new FileReader()
    reader.onload = (ev) => {
      editor?.chain().focus().setImage({ src: ev.target.result }).run()
    }
    reader.readAsDataURL(file)
    e.target.value = ''
  }

  const currentColor = editor?.getAttributes('textStyle').color ?? '#000000'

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

        {/* Text color */}
        <label className="toolbar-color-btn" title="文字顏色">
          <input
            type="color"
            value={currentColor}
            onChange={e => editor?.chain().focus().setColor(e.target.value).run()}
          />
          <span className="color-icon" style={{ borderBottomColor: currentColor }}>A</span>
        </label>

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
        <ToolbarBtn active={false} onClick={handleInsertImage} title="插入圖片（拖拉四角可調整大小）">
          🖼
        </ToolbarBtn>

        <span className="toolbar-divider" />

        {/* Text alignment dropdown */}
        <AlignDropdown editor={editor} />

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

      {/* Hidden file input for local image upload */}
      <input
        ref={imageInputRef}
        type="file"
        accept="image/*"
        style={{ display: 'none' }}
        onChange={handleImageFileChange}
      />

      {/* ── Print-only area (mirrors editor content for clean PDF output) ── */}
      <div
        className="print-area"
        dangerouslySetInnerHTML={{ __html: editor?.getHTML() ?? initialHtml }}
      />

      {/* ── Action bar — in-flow, content aligned to 1024px column ─────────── */}
      <div className="final-report-actions no-print">
        <div className="final-report-actions__inner">
          <button type="button" className="btn btn--secondary" onClick={onReset}>
            返回首頁
          </button>
          <button type="button" className="btn btn--secondary" onClick={onBack}>
            上一步
          </button>
          <button type="button" className="btn btn--primary btn--lg" onClick={handleExportPdf} disabled={isPrinting}>
            {isPrinting ? '準備中…' : '匯出 PDF'}
          </button>
        </div>
      </div>
    </div>
  )
}
