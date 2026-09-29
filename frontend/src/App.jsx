import { useState } from 'react'
import './App.css'

function App() {
  const [instruction, setInstruction] = useState("")
  const [response, setResponse] = useState(null)
  const [loading, setLoading] = useState(false)
  const [inserting, setInserting] = useState(false) 

  // IDs
  const DID = "f50e28300b77e78d0c047b45"
  const WID = "7bc9dfac7226c7a02984cc3a"
  const PART_STUDIO_EID ="8b2be211d08ae2a28cf4a353"
  const ASSEMBLY_EID    = "c2048ce402c48fc44e04369a"

  const handleSend = async () => {
    if (!instruction) return;
    setLoading(true);
    setResponse(null);

    try {
      const res = await fetch("http://localhost:8000/assistant", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ did: DID, wid: WID, eid: PART_STUDIO_EID, instruction })
      });
      const data = await res.json();
      setResponse(data);
    } catch (error) {
      setResponse({ response_type: "recommendation", found: false, message: "Backend error." });
    } finally {
      setLoading(false);
    }
  };

  const handleInsert = async () => {
    setInserting(true);
    try {
      // When we insert parts, we use ASSEMBLY_EID
      const res = await fetch("http://localhost:8000/insert-part", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          did: DID,
          wid: WID,
          eid: ASSEMBLY_EID,
          part_spec: "M8"
        })
      });
      const data = await res.json();
      if (data.status === "success") {
        alert(data.msg + "\n\n(Go check your Onshape tab!)");
      } else {
        alert("Insert Failed: " + data.msg);
      }
    } catch (e) {
      alert("Network Error");
    } finally {
      setInserting(false);
    }
  };

  return (
    <div style={{ 
      padding: '30px', 
      fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif', 
      maxWidth: '900px', 
      margin: '0 auto',
      backgroundColor: '#1e1e1e', 
      minHeight: '100vh',
      color: '#fff'
    }}>
      {/* Header */}
      <div style={{marginBottom:'30px', borderBottom:'1px solid #333', paddingBottom:'20px'}}>
        <h1 style={{margin:0, fontSize:'28px', display:'flex', alignItems:'center', gap:'10px'}}>
          <span></span> CAD Copilot <span style={{fontSize:'12px', background:'#1d5bba', padding:'2px 8px', borderRadius:'4px'}}>PRO</span>
        </h1>
        <p style={{color:'#888', margin:'5px 0 0 0'}}>Context-Aware Assembly Assistant</p>
      </div>
      
      {/* Input */}
      <div style={{ display: 'flex', gap: '15px', marginBottom: '40px' }}>
        <input 
          type="text" 
          value={instruction}
          onChange={(e) => setInstruction(e.target.value)}
          placeholder="Command: e.g. Insert screw for Top Die Shoe"
          style={{ 
            flex: 1, padding: '15px', borderRadius: '6px', border: '1px solid #444',
            fontSize: '16px', backgroundColor: '#2d2d2d', color: '#fff', outline:'none'
          }}
          onKeyDown={(e) => e.key === 'Enter' && handleSend()}
        />
        <button 
          onClick={handleSend}
          disabled={loading}
          style={{ 
            padding: '0 30px', fontSize: '16px', cursor: 'pointer', 
            backgroundColor: '#1d5bba', color: 'white', border: 'none', borderRadius: '6px', fontWeight:'bold'
          }}
        >
          {loading ? "Computing..." : "Execute"}
        </button>
      </div>

      {/* Main Result Area */}
      {response && (response.response_type === 'unknown' || (response.response_type === 'recommendation' && !response.found)) && (
        <div style={{
          backgroundColor: '#ffebee',
          color: '#c62828',
          padding: '15px',
          borderRadius: '8px',
          border: '1px solid #ef9a9a',
          marginTop: '20px'
        }}>
          <strong>{response.response_type === 'unknown' ? "Not sure what you meant:" : "Error:"}</strong> {response.message}
        </div>
      )}

      {response && response.response_type === 'completeness' && (
        <div style={{backgroundColor:'#2d2d2d', padding:'25px', borderRadius:'12px', border:'1px solid #444', animation: 'fadeIn 0.5s ease'}}>
          <div style={{color:'#888', textTransform:'uppercase', fontSize:'12px', fontWeight:'bold', marginBottom:'20px', letterSpacing:'1px'}}>
            Data Completeness — {response.assembly_name}
          </div>
          <p style={{color:'#ddd', lineHeight:'1.6', marginTop:0}}>{response.summary}</p>
          <div style={{marginTop:'20px', paddingTop:'20px', borderTop:'1px solid #444'}}>
            <div style={{fontSize:'13px', color:'#e57373', fontWeight:'bold', marginBottom:'8px'}}>
              Missing material ({response.missing_material.length})
            </div>
            <ul style={{paddingLeft:'20px', margin:0, color:'#ddd', lineHeight:'1.8'}}>
              {response.missing_material.map((name, i) => <li key={i}>{name}</li>)}
            </ul>
          </div>
          <div style={{marginTop:'20px', paddingTop:'20px', borderTop:'1px solid #444'}}>
            <div style={{fontSize:'13px', color:'#ffb74d', fontWeight:'bold', marginBottom:'8px'}}>
              Missing standards ({response.missing_standards.length})
            </div>
            <ul style={{paddingLeft:'20px', margin:0, color:'#ddd', lineHeight:'1.8'}}>
              {response.missing_standards.map((name, i) => <li key={i}>{name}</li>)}
            </ul>
          </div>
        </div>
      )}

      {response && response.response_type === 'impact' && (
        <div style={{backgroundColor:'#2d2d2d', padding:'25px', borderRadius:'12px', border:'1px solid #444', animation: 'fadeIn 0.5s ease'}}>
          <div style={{color:'#888', textTransform:'uppercase', fontSize:'12px', fontWeight:'bold', marginBottom:'20px', letterSpacing:'1px'}}>
            Impact Analysis — {response.standard}
          </div>
          <p style={{color:'#ddd', lineHeight:'1.6', marginTop:0}}>{response.summary}</p>
          <div style={{marginTop:'20px', paddingTop:'20px', borderTop:'1px solid #444'}}>
            <div style={{fontSize:'13px', color:'#4caf50', fontWeight:'bold', marginBottom:'8px'}}>
              Directly affected parts ({response.directly_affected.length})
            </div>
            <ul style={{paddingLeft:'20px', margin:0, color:'#ddd', lineHeight:'1.8'}}>
              {response.directly_affected.map((row, i) => (
                <li key={i}>{row.part} <span style={{color:'#888'}}>({row.material || 'unknown material'})</span></li>
              ))}
            </ul>
          </div>
          {response.secondary_affected.length > 0 && (
            <div style={{marginTop:'20px', paddingTop:'20px', borderTop:'1px solid #444'}}>
              <div style={{fontSize:'13px', color:'#ffb74d', fontWeight:'bold', marginBottom:'8px'}}>
                Connected parts worth re-checking ({response.secondary_affected.length})
              </div>
              <ul style={{paddingLeft:'20px', margin:0, color:'#ddd', lineHeight:'1.8'}}>
                {response.secondary_affected.map((name, i) => <li key={i}>{name}</li>)}
              </ul>
            </div>
          )}
        </div>
      )}

      {response && response.response_type === 'recommendation' && response.found && (
        <div style={{ display:'grid', gridTemplateColumns: '1fr 1.4fr', gap:'25px', animation: 'fadeIn 0.5s ease' }}>
          
          {/* Left Column: Logic */}
          <div style={{backgroundColor:'#2d2d2d', padding:'25px', borderRadius:'12px', border:'1px solid #444', height:'fit-content'}}>
            <div style={{color:'#888', textTransform:'uppercase', fontSize:'12px', fontWeight:'bold', marginBottom:'20px', letterSpacing:'1px', display:'flex', alignItems:'center', gap:'8px'}}>
              <span></span> Reasoning Engine
            </div>
            <ul style={{paddingLeft:'20px', margin:0, color:'#ddd', lineHeight:'1.8'}}>
              {response.analysis.logic.map((log, i) => (
                 <li key={i} style={{marginBottom:'10px'}}>
                   {log.includes('Grip Length') ? <strong style={{color:'#4caf50', fontSize:'1.1em'}}>{log}</strong> : log}
                 </li>
              ))}
            </ul>
            <div style={{marginTop:'30px', paddingTop:'20px', borderTop:'1px solid #444'}}>
              <div style={{fontSize:'14px', color:'#aaa', marginBottom:'5px'}}>Recommendation:</div>
              <div style={{fontSize:'20px', fontWeight:'bold', color:'#fff'}}>{response.recommendation.title}</div>
            </div>
          </div>

          {/* Right Column: UI Simulation */}
          <div style={{backgroundColor:'#fff', borderRadius:'12px', overflow:'hidden', color:'#333', boxShadow:'0 10px 30px rgba(0,0,0,0.3)'}}>
            
            <div style={{backgroundColor:'#fff3cd', padding:'15px 20px', borderBottom:'1px solid #ffeeba'}}>
              <div style={{fontSize:'12px', fontWeight:'bold', color:'#856404', marginBottom:'8px', textTransform:'uppercase'}}>
                <span>Navigation Guide</span>
              </div>
              <div style={{fontSize:'14px', color:'#856404', lineHeight:'1.5'}}>
                 {response.onshape_instruction.navigation_steps.map((step, idx) => (
                   <div key={idx} dangerouslySetInnerHTML={{ __html: step }} style={{marginBottom:'4px'}}/>
                 ))}
              </div>
            </div>

            <div style={{backgroundColor:'#f1f1f1', padding:'12px 20px', borderBottom:'1px solid #ddd', display:'flex', justifyContent:'space-between', alignItems:'center'}}>
              <span style={{fontWeight:'bold', fontSize:'15px', color:'#333'}}>
                {response.onshape_instruction.tool_name}
              </span>
              <span style={{fontSize:'18px'}}></span>
            </div>

            <div style={{padding:'20px 25px'}}>
              {response.onshape_instruction.ui_panel.map((field, idx) => (
                <div key={idx} style={{marginBottom:'12px', display:'flex', alignItems:'center'}}>
                  <div style={{width:'100px', fontSize:'13px', color:'#666', textAlign:'right', paddingRight:'15px'}}>
                    {field.label}:
                  </div>
                  <div style={{flex:1, position:'relative'}}>
                    <div style={{
                      padding:'8px 12px', 
                      borderRadius:'4px', 
                      border: field.highlight ? '2px solid #1d5bba' : '1px solid #ccc', 
                      backgroundColor: field.highlight ? '#e6f0ff' : '#fff',
                      fontSize:'14px',
                      fontWeight: field.highlight ? 'bold' : 'normal',
                      color:'#333'
                    }}>
                      {field.value}
                    </div>
                    {field.note && (
                      <div style={{
                        position:'absolute', right:'-8px', top:'-22px', 
                        backgroundColor:'#d32f2f', color:'white', fontSize:'10px', fontWeight:'bold',
                        padding:'2px 6px', borderRadius:'4px', whiteSpace:'nowrap', boxShadow:'0 2px 4px rgba(0,0,0,0.2)'
                      }}>
                        {field.note}
                      </div>
                    )}
                  </div>
                </div>
              ))}
              
              <div style={{marginTop:'25px', paddingTop:'15px', borderTop:'1px dashed #ddd', textAlign:'center'}}>
                <div style={{fontSize:'14px', fontWeight:'bold', color:'#d32f2f', marginBottom:'10px'}}>
                  {response.onshape_instruction.final_action}
                </div>
                <button 
                  onClick={handleInsert} 
                  disabled={inserting}
                  style={{
                    backgroundColor: inserting ? '#ccc' : '#1d5bba', 
                    color: 'white', border: 'none', 
                    padding: '10px 40px', borderRadius:'6px', fontWeight:'bold', cursor: inserting ? 'wait' : 'pointer',
                    boxShadow:'0 4px 6px rgba(29, 91, 186, 0.3)'
                  }}>
                  {inserting ? "Inserting..." : "Insert"}
                </button>
              </div>
            </div>
          </div>

        </div>
      )}
    </div>
  )
}

export default App