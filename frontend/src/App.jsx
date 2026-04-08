import { useState } from 'react'

function App() {
  // 1. 這裡可以寫 JavaScript 邏輯 (宣告變數)
  const [company, setCompany] = useState('台積電 (TSMC)')
  const [score, setScore] = useState(85)

  // 2. return 裡面寫的是長得很像 HTML 的 JSX (負責畫面)
  return (
    <div style={{ padding: '40px', fontFamily: 'sans-serif', textAlign: 'left' }}>
      <h1 style={{ color: '#2e7d32' }}> 我在測試前端～ 🌱 ESG 永續報告分析系統</h1>
      <p>歡迎來到前端開發環境！這是我們的主儀表板。</p>
      
      {/* 這是一個模擬的報告卡片 */}
      <div style={{ 
        border: '1px solid #ccc', 
        padding: '20px', 
        borderRadius: '8px', 
        marginTop: '20px',
        boxShadow: '0 4px 8px rgba(0,0,0,0.1)',
        maxWidth: '400px'
      }}>
        <h2>📊 {company} - 分析摘要</h2>
        <p>目前綜合評分：<strong style={{ fontSize: '24px', color: '#1976d2' }}>{score}</strong></p>
        
        {/* 一個可以互動的按鈕 */}
        <button 
          onClick={() => setScore(score + 5)}
          style={{ 
            padding: '10px 15px', 
            background: '#1976d2', 
            color: 'white', 
            border: 'none', 
            borderRadius: '5px', 
            cursor: 'pointer',
            fontSize: '16px'
          }}
        >
          模擬 Agent 更新分數
        </button>
      </div>
    </div>
  )
}

export default App