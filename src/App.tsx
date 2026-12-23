import { Fragment, useEffect, useState } from 'react'
import {
  LayoutDashboard, Building2, Users, CalendarClock, WalletCards, Landmark,
  Umbrella, ReceiptText, FileBarChart, Settings, Search, Bell, ChevronDown,
  Plus, Download, MoreHorizontal, CheckCircle2, Clock3, Menu, LogOut,
  Upload, Save, AlertTriangle, History, XCircle, Moon, Sun
} from 'lucide-react'

type View = 'dashboard'|'companies'|'employees'|'payroll'|'attendance'|'leaves'|'loans'|'reports'|'settings'
type Employee = {id:number; employee_no:string; company_id:number; branch_id:number; department_id:number; first_name:string; last_name:string; email:string|null; position:string; employment_type:string; pay_frequency:string; attendance_tracked:boolean; department_name:string; branch_name?:string|null; company_name:string; monthly_salary:number; status:string}
type Company = {id:number; code:string; name:string; registered_name:string; address:string; tin:string; status:string; employees:number; branches:number}
type AttendanceRecord = {work_date:string; time_in:string|null; time_out:string|null; hours_worked:number|null; status:string}
type PayrollPeriod = {id:number; company_id:number; name:string; start_date:string; end_date:string; frequency:string; status:string}
type PayrollRun = {id:number; period_id:number; company_id:number; employee_no:string; first_name:string; last_name:string; basic_pay?:number; gross_pay:number; total_deductions:number; net_pay:number; status:string; attendance_tracked:boolean; sss?:number; philhealth?:number; pagibig?:number; withholding_tax?:number; loan_deductions?:number; attendance_days?:number; late_minutes?:number; undertime_minutes?:number; overtime_minutes?:number; overtime_pay?:number; attendance_records?:AttendanceRecord[]; company_name?:string; period_name?:string}
type AttendanceImport = {batch_id:string; company_id:number; company_name:string; original_filename:string; status:string; date_start:string; date_end:string; sheet_name?:string; total_records:number; matched_count:number; new_count:number; imported_count:number; duplicate_count:number; rejected_count:number; review_count:number; created_at:string; employees?:any[]; rows?:any[]; duplicate_upload?:boolean; columns?:string[]; column_mapping?:Record<string,string>; payroll_periods_updated?:number[]}

const apiBaseUrl = import.meta.env.VITE_API_BASE_URL?.trim().replace(/\/+$/, '') || ''

const nav = [
  ['dashboard','Dashboard',LayoutDashboard], ['companies','Companies',Building2], ['employees','Employees',Users],
  ['attendance','Biometric Import',CalendarClock], ['payroll','Payroll',WalletCards], ['loans','Loans & Advances',Landmark],
  ['leaves','Leave Management',Umbrella], ['reports','Reports',FileBarChart], ['settings','Settings',Settings]
] as const

async function api(path:string, options?:RequestInit) {
  const route=path.split('?')[0]
  const method=(options?.method||'GET').toUpperCase()
  const supabaseMasterDataRoute=/^\/(companies|employees|branches|departments)(\/|\?|$)/.test(path)
  const supabaseAttendanceRead=method==='GET'&&(
    route==='/attendance/imports'||
    route==='/attendance/summary'||
    /^\/attendance\/policies\/\d+$/.test(route)||
    /^\/attendance\/imports\/[^/]+$/.test(route)
  )
  if(supabaseMasterDataRoute||supabaseAttendanceRead){
    const {supabaseApi}=await import('./lib/supabase-api')
    return supabaseApi(path,options)
  }
  const headers=new Headers(options?.headers)
  if(!(options?.body instanceof FormData)) headers.set('Content-Type','application/json')
  const token=localStorage.getItem('access_token')
  if(token) headers.set('Authorization',`Bearer ${token}`)
  let res:Response
  try { res=await fetch(`${apiBaseUrl}/api${path}`,{...options,headers}) }
  catch { throw new Error('Cannot reach the payroll API. Check the API URL and backend availability.') }
  const text=await res.text()
  let data:any=null
  if(text){try{data=JSON.parse(text)}catch{data={detail:text}}}
  if(!res.ok) throw new Error(data?.detail || `Request failed (${res.status})`)
  return data
}

const peso=(n:number)=>new Intl.NumberFormat('en-PH',{style:'currency',currency:'PHP'}).format(n||0)

function splitImportedName(name:string){
  const cleaned=name.trim().replace(/\s+/g,' ')
  const comma=cleaned.indexOf(',')
  if(comma>=0)return {first_name:cleaned.slice(comma+1).trim(),last_name:cleaned.slice(0,comma).trim()}
  const [first_name='',...last]=cleaned.split(' ')
  return {first_name,last_name:last.join(' ')}
}

function candidateFormValues(employee:any,defaultCompanyId:string):Record<string,string>{
  const registration=employee.registration||{}
  const name=splitImportedName(employee.employee_name||'')
  return {
    employee_no:registration.employee_no||'',
    company_id:String(registration.company_id||defaultCompanyId),
    first_name:registration.first_name||name.first_name,
    last_name:registration.last_name||name.last_name,
    email:registration.email||'',
    position:registration.position||'',
    employment_type:registration.employment_type||'Regular',
    pay_frequency:registration.pay_frequency||'Semi-monthly',
    attendance_tracked:registration.attendance_tracked===false?'false':'true',
    department_id:registration.department_id?String(registration.department_id):'',
    branch_id:registration.branch_id?String(registration.branch_id):'',
    monthly_salary:registration.monthly_salary?String(registration.monthly_salary):''
  }
}

function Login({onLogin,sessionError}:{onLogin:(u:any)=>void;sessionError:string}) {
  const [email,setEmail]=useState('admin@payrollpro.ph')
  const [password,setPassword]=useState('Admin@123')
  const [error,setError]=useState(sessionError)
  const submit=async(e:React.FormEvent)=>{
    e.preventDefault(); setError('')
    try {
      const {signInAsAdmin}=await import('./lib/supabase')
      onLogin(await signInAsAdmin(email,password))
    }
    catch(err:any){ setError(err.message) }
  }
  return <main className="login-page">
    <section className="login-brand">
      <div className="brand-mark">D<span>V</span></div>
      <div><h1>Dynatos Ventures</h1><p>COMPANY INC.</p></div>
    </section>
    <form className="login-card" onSubmit={submit}>
      <p className="eyebrow">SECURE COMPANY ACCESS</p>
      <h2>Welcome back</h2>
      <label>Email address<input value={email} onChange={e=>setEmail(e.target.value)} type="email" required /></label>
      <label>Password<input value={password} onChange={e=>setPassword(e.target.value)} type="password" required /></label>
      {error && <div className="form-error">{error}</div>}
      <button className="primary-btn" type="submit">Sign in</button>
    </form>
  </main>
}

export default function App(){
  const [user,setUser]=useState<any>(null)
  const [authReady,setAuthReady]=useState(false)
  const [sessionError,setSessionError]=useState('')
  const [view,setView]=useState<View>('dashboard')
  const [mobileOpen,setMobileOpen]=useState(false)
  const [theme,setTheme]=useState<'light'|'dark'>(()=>localStorage.getItem('payroll-theme')==='dark'?'dark':'light')
  useEffect(()=>{
    let active=true
    const restoreSession=async()=>{
      const {getAdminProfile,supabase}=await import('./lib/supabase')
      if(!supabase)return
      const {data,error}=await supabase.auth.getSession()
      if(error)throw new Error(`Could not restore your Supabase session: ${error.message}`)
      if(data.session){
        try {
          const profile=await getAdminProfile(data.session.user.id)
          if(active)setUser(profile)
        } catch(profileError) {
          const {error:signOutError}=await supabase.auth.signOut()
          if(signOutError){
            const message=profileError instanceof Error?profileError.message:'Could not load your payroll profile.'
            throw new Error(`${message} Sign-out also failed: ${signOutError.message}`)
          }
          throw profileError
        }
      }
    }
    restoreSession()
      .catch(error=>{if(active)setSessionError(error instanceof Error?error.message:'Could not restore your session.')})
      .finally(()=>{if(active)setAuthReady(true)})
    return ()=>{active=false}
  },[])
  useEffect(()=>{
    document.documentElement.dataset.theme=theme
    localStorage.setItem('payroll-theme',theme)
  },[theme])
  const signOut=async()=>{
    try {
      const {requireSupabase}=await import('./lib/supabase')
      const {error}=await requireSupabase().auth.signOut()
      if(error)throw new Error(error.message)
      setUser(null)
    } catch(err) {
      window.alert(err instanceof Error?err.message:'Sign-out failed')
    }
  }
  if(!authReady) return <main className="login-page"><div className="loading">Checking session...</div></main>
  if(!user) return <Login onLogin={setUser} sessionError={sessionError}/>
  return <div className="app-shell">
    <aside className={mobileOpen?'sidebar open':'sidebar'}>
      <div className="brand"><div className="brand-mark small">D<span>V</span></div><div><strong>Dynatos Ventures</strong><small>COMPANY INC.</small></div></div>
      <nav>{nav.map(([id,label,Icon])=><button key={id} className={view===id?'active':''} onClick={()=>{setView(id);setMobileOpen(false)}}><Icon size={18}/><span>{label}</span></button>)}</nav>
      <div className="sidebar-user"><div className="avatar">MS</div><div><strong>{user.name}</strong><small>{user.role}</small></div><LogOut size={16} onClick={signOut}/></div>
    </aside>
    <main className="main">
      <header className="topbar">
        <button className="menu-btn" onClick={()=>setMobileOpen(!mobileOpen)}><Menu size={20}/></button>
        <div className="search"><Search size={17}/><input placeholder="Search employees, companies, reports..." /></div>
        <div className="top-actions"><button className="icon-btn"><Bell size={18}/><i/></button><button className="icon-btn theme-toggle" type="button" aria-label={theme==='dark'?'Switch to light mode':'Switch to dark mode'} aria-pressed={theme==='dark'} title={theme==='dark'?'Switch to light mode':'Switch to dark mode'} onClick={()=>setTheme(current=>current==='dark'?'light':'dark')}>{theme==='dark'?<Sun size={18}/>:<Moon size={18}/>}</button><button className="profile-btn">MS <ChevronDown size={14}/></button></div>
      </header>
      <div className="content">
        {view==='dashboard'&&<Dashboard onNavigate={setView} userName={user.name}/>}
        {view==='companies'&&<Companies />}
        {view==='employees'&&<Employees />}
        {view==='payroll'&&<Payroll />}
        {view==='attendance'&&<BiometricAttendance />}
        {view==='leaves'&&<Placeholder title="Leave Management" subtitle="Review leave applications and maintain employee leave balances." />}
        {view==='loans'&&<Placeholder title="Loans & Cash Advances" subtitle="Manage employee loan applications, balances and repayments." />}
        {view==='reports'&&<FinancialReports />}
        {view==='settings'&&<Placeholder title="System Settings" subtitle="Configure statutory tables, pay schedules and organization permissions." />}
      </div>
    </main>
  </div>
}

function PageHeader({title,subtitle,action}:{title:string;subtitle:string;action?:React.ReactNode}) {
  return <div className="page-header"><div><p className="eyebrow">PAYROLL MANAGEMENT</p><h1>{title}</h1><p>{subtitle}</p></div>{action}</div>
}

function Dashboard({onNavigate,userName}:{onNavigate:(v:View)=>void;userName:string}) {
  const [data,setData]=useState<any>(null)
  const [error,setError]=useState('')
  useEffect(()=>{
    let active=true
    const load=async()=>{
      const {requireSupabase}=await import('./lib/supabase')
      const client=requireSupabase()
      const [companiesResult,employeesResult,runsResult,activityResult]=await Promise.all([
        client.from('companies').select('id,name,status'),
        client.from('employees').select('company_id,monthly_salary,status'),
        client.from('payroll_runs').select('net_pay,status'),
        client.from('audit_logs').select('action,affected_record,created_at').order('id',{ascending:false}).limit(8)
      ])
      const failure=[companiesResult,employeesResult,runsResult,activityResult].find(result=>result.error)?.error
      if(failure)throw new Error(`Could not load dashboard: ${failure.message}`)
      const companies=companiesResult.data||[]
      const employees=employeesResult.data||[]
      const runs=runsResult.data||[]
      const activeCompanies=companies.filter(company=>company.status==='Active')
      const nextData={
        companies:activeCompanies.length,
        employees:employees.filter(employee=>employee.status==='Active').length,
        monthlyPayroll:runs.reduce((total,run)=>total+Number(run.net_pay||0),0),
        pendingApprovals:runs.filter(run=>run.status!=='Finalized').length,
        companySummary:activeCompanies.map(company=>{
          const companyEmployees=employees.filter(employee=>employee.company_id===company.id)
          return {
            name:company.name,
            employees:companyEmployees.length,
            monthly_cost:companyEmployees.reduce((total,employee)=>total+Number(employee.monthly_salary||0),0)
          }
        }),
        recentActivity:activityResult.data||[]
      }
      if(active)setData(nextData)
    }
    load().catch(err=>{if(active)setError(err instanceof Error?err.message:'Could not load dashboard.')})
    return ()=>{active=false}
  },[])
  if(error)return <div className="form-error">{error}</div>
  if(!data) return <div className="loading">Loading dashboard...</div>
  const cards=[
    ['Active Employees',data.employees,'+8 this month','employees'],['Companies',data.companies,'Across 4 branches','companies'],
    ['Monthly Payroll',peso(data.monthlyPayroll),'Current period','payroll'],['Pending Approvals',data.pendingApprovals,'Requires attention','payroll']
  ] as const
  const hour=new Date().getHours()
  const greeting=hour<12?'Good morning':hour<18?'Good afternoon':'Good evening'
  return <>
    <PageHeader title={`${greeting}, ${userName}`} subtitle="Here is your payroll overview for December 2026." action={<button className="primary-btn" onClick={()=>onNavigate('payroll')}><WalletCards size={17}/> Run payroll</button>}/>
    <div className="stats-grid">{cards.map(([title,value,meta,to])=><button className="stat-card" key={title} onClick={()=>onNavigate(to)}>
      <span>{title}</span><strong>{value}</strong><small>{meta}</small>
    </button>)}</div>
    <div className="dashboard-grid">
      <section className="panel"><div className="panel-head"><div><h2>Company payroll overview</h2><p>Monthly payroll cost by company</p></div><button className="outline-btn"><Download size={15}/> Export</button></div>
        <div className="company-bars">{data.companySummary.map((c:any)=><div className="bar-row" key={c.name}><div><strong>{c.name}</strong><span>{c.employees} employees</span></div><div className="bar-track"><div style={{width:`${Math.min(100,Math.max(12,c.monthly_cost/100000))}%`}}/></div><b>{peso(c.monthly_cost)}</b></div>)}</div>
      </section>
      <section className="panel"><div className="panel-head"><div><h2>Recent activity</h2><p>Latest system transactions</p></div></div>
        <div className="activity-list">{data.recentActivity.length?data.recentActivity.map((a:any,i:number)=><div className="activity" key={i}><CheckCircle2 size={18}/><div><strong>{a.action}</strong><span>{a.affected_record}</span></div><small>{new Date(a.created_at).toLocaleDateString()}</small></div>):<div className="empty-activity"><Clock3 size={22}/><span>No recent activity</span></div>}</div>
      </section>
    </div>
  </>
}

function Companies(){
  const [items,setItems]=useState<Company[]>([])
  const [open,setOpen]=useState(false)
  const [editingId,setEditingId]=useState<number|null>(null)
  const [companyBusy,setCompanyBusy]=useState(false)
  const [companyError,setCompanyError]=useState('')
  const [menuId,setMenuId]=useState<number|null>(null)
  const [managingCompany,setManagingCompany]=useState<Company|null>(null)
  const [unitBranches,setUnitBranches]=useState<any[]>([])
  const [unitDepartments,setUnitDepartments]=useState<any[]>([])
  const [branchName,setBranchName]=useState('')
  const [departmentName,setDepartmentName]=useState('')
  const [unitError,setUnitError]=useState('')
  const [unitNotice,setUnitNotice]=useState('')
  const [unitBusy,setUnitBusy]=useState(false)
  const [form,setForm]=useState({code:'',name:'',registered_name:'',address:'',tin:''})
  const load=async()=>{try{setItems(await api('/companies'))}catch(err){setUnitError(err instanceof Error?err.message:'Could not load companies')}}
  useEffect(()=>{load()},[])
  const openAddCompany=()=>{
    setEditingId(null);setCompanyError('')
    setForm({code:'',name:'',registered_name:'',address:'',tin:''})
    setOpen(true)
  }
  const openEditCompany=(company:Company)=>{
    setEditingId(company.id);setCompanyError('');setMenuId(null)
    setForm({
      code:company.code||'',name:company.name||'',
      registered_name:company.registered_name||'',address:company.address||'',tin:company.tin||''
    })
    setOpen(true)
  }
  const saveCompany=async(e:React.FormEvent)=>{
    e.preventDefault();setCompanyBusy(true);setCompanyError('')
    try{
      await api(editingId?`/companies/${editingId}`:'/companies',{
        method:editingId?'PUT':'POST',body:JSON.stringify(form)
      })
      setOpen(false);await load()
    }catch(err){setCompanyError(err instanceof Error?err.message:'Could not save company')}
    finally{setCompanyBusy(false)}
  }
  const openUnits=async(company:Company)=>{
    setManagingCompany(company);setMenuId(null);setUnitError('');setUnitNotice('')
    setBranchName('');setDepartmentName('')
    try{
      const [branches,departments]=await Promise.all([
        api(`/branches?company_id=${company.id}`),api(`/departments?company_id=${company.id}`)
      ])
      setUnitBranches(branches);setUnitDepartments(departments)
    }catch(err){setUnitError(err instanceof Error?err.message:'Could not load company departments and branches')}
  }
  const addUnit=async(event:React.FormEvent,kind:'branch'|'department')=>{
    event.preventDefault()
    if(!managingCompany)return
    const name=(kind==='branch'?branchName:departmentName).trim()
    if(!name)return
    setUnitBusy(true);setUnitError('');setUnitNotice('')
    try{
      await api(`/${kind==='branch'?'branches':'departments'}`,{
        method:'POST',body:JSON.stringify({company_id:managingCompany.id,name})
      })
      const [branches,departments]=await Promise.all([
        api(`/branches?company_id=${managingCompany.id}`),
        api(`/departments?company_id=${managingCompany.id}`)
      ])
      setUnitBranches(branches);setUnitDepartments(departments)
      if(kind==='branch')setBranchName('');else setDepartmentName('')
      setUnitNotice(`${kind==='branch'?'Branch':'Department'} added and available in employee forms.`)
      await load()
    }catch(err){setUnitError(err instanceof Error?err.message:`Could not add ${kind}`)}
    finally{setUnitBusy(false)}
  }
  const deleteCompany=async(company:Company)=>{
    const confirmed=window.confirm(
      `Permanently delete ${company.name}? This is allowed only when it has no linked employees, branches, departments, payroll, imports, users, or audit records.`
    )
    if(!confirmed)return
    setMenuId(null);setUnitError('')
    try{
      await api(`/companies/${company.id}`,{method:'DELETE'})
      await load()
    }catch(err){setUnitError(err instanceof Error?err.message:'Could not delete company')}
  }
  return <>
    <PageHeader title="Companies" subtitle="Manage subsidiaries and corporate payroll configurations." action={<button className="primary-btn" onClick={openAddCompany}><Plus size={17}/> Add company</button>}/>
    {unitError&&!managingCompany&&<div className="attendance-alert error" role="alert">{unitError}</div>}
    <div className="table-card"><div className="table-toolbar"><div className="search compact"><Search size={16}/><input placeholder="Search companies..." /></div><button className="outline-btn">Filters</button></div>
      <table><thead><tr><th>Company</th><th>TIN</th><th>Branches</th><th>Employees</th><th>Status</th><th/></tr></thead><tbody>{items.map(c=><tr key={c.id}><td><div className="company-cell"><div className="company-logo">{c.code.slice(0,2)}</div><div><strong>{c.name}</strong><span>{c.code}</span></div></div></td><td>{c.tin}</td><td>{c.branches}</td><td>{c.employees}</td><td><span className="status active">{c.status}</span></td><td className="employee-actions"><button type="button" className="icon-btn" aria-label={`Actions for ${c.name}`} onClick={()=>setMenuId(menuId===c.id?null:c.id)}><MoreHorizontal size={18}/></button>{menuId===c.id&&<div className="employee-menu"><button type="button" onClick={()=>openEditCompany(c)}>Edit company</button><button type="button" onClick={()=>openUnits(c)}>Manage branches &amp; departments</button><button type="button" className="text-danger" onClick={()=>deleteCompany(c)}>Delete company</button></div>}</td></tr>)}</tbody></table>
    </div>
    {open&&<div className="modal-backdrop"><form className="modal" onSubmit={saveCompany}><h2>{editingId?'Edit company':'Add company'}</h2><div className="form-grid">{Object.entries({code:'Company code',name:'Company name',registered_name:'Registered name',address:'Address',tin:'TIN'}).map(([key,label])=><label key={key}>{label}<input required value={(form as any)[key]} onChange={e=>setForm({...form,[key]:e.target.value})}/></label>)}</div>{companyError&&<div className="form-error" role="alert">{companyError}</div>}<div className="modal-actions"><button type="button" className="outline-btn" disabled={companyBusy} onClick={()=>setOpen(false)}>Cancel</button><button className="primary-btn" disabled={companyBusy}>{companyBusy?'Saving...':editingId?'Save changes':'Create company'}</button></div></form></div>}
    {managingCompany&&<div className="modal-backdrop"><section className="modal wide unit-modal" aria-label={`Manage units for ${managingCompany.name}`}>
      <div className="unit-modal-heading"><div><h2>Manage branches &amp; departments</h2><p>{managingCompany.name}</p></div><button type="button" className="outline-btn" onClick={()=>setManagingCompany(null)}>Close</button></div>
      {unitError&&<div className="attendance-alert error" role="alert">{unitError}</div>}
      {unitNotice&&<div className="attendance-alert success" role="status">{unitNotice}</div>}
      <div className="unit-management">
        <section><h3>Branches</h3><ul>{unitBranches.map(item=><li key={item.id}>{item.name}</li>)}</ul>{unitBranches.length===0&&<p className="empty-note">No branches yet.</p>}<form onSubmit={e=>addUnit(e,'branch')}><label>New branch<input required value={branchName} onChange={e=>setBranchName(e.target.value)}/></label><button className="outline-btn" disabled={unitBusy}>Add branch</button></form></section>
        <section><h3>Departments</h3><ul>{unitDepartments.map(item=><li key={item.id}>{item.name}</li>)}</ul>{unitDepartments.length===0&&<p className="empty-note">No departments yet.</p>}<form onSubmit={e=>addUnit(e,'department')}><label>New department<input required value={departmentName} onChange={e=>setDepartmentName(e.target.value)}/></label><button className="outline-btn" disabled={unitBusy}>Add department</button></form></section>
      </div>
    </section></div>}
  </>
}

function Employees(){
  const [items,setItems]=useState<Employee[]>([])
  const [companies,setCompanies]=useState<Company[]>([])
  const [branches,setBranches]=useState<any[]>([])
  const [departments,setDepartments]=useState<any[]>([])
  const [open,setOpen]=useState(false)
  const [editingId,setEditingId]=useState<number|null>(null)
  const [menuId,setMenuId]=useState<number|null>(null)
  const [query,setQuery]=useState('')
  const [filtersOpen,setFiltersOpen]=useState(false)
  const [companyFilter,setCompanyFilter]=useState('')
  const [statusFilter,setStatusFilter]=useState('')
  const [busy,setBusy]=useState(false)
  const [exporting,setExporting]=useState(false)
  const [error,setError]=useState('')
  const [form,setForm]=useState({employee_no:'',company_id:'',branch_id:'',department_id:'',first_name:'',last_name:'',email:'',position:'',employment_type:'Regular',pay_frequency:'Semi-monthly',attendance_tracked:true,monthly_salary:''})
  const load=async()=>{
    try{setItems(await api('/employees'))}
    catch(err){setError(err instanceof Error?err.message:'Could not load employees')}
  }
  useEffect(()=>{
    Promise.all([api('/employees'),api('/companies')])
      .then(([employeeData,companyData])=>{
        setItems(employeeData)
        setCompanies(companyData)
        setForm(current=>current.company_id?current:{...current,company_id:String(companyData[0]?.id||'')})
      })
      .catch(err=>setError(err instanceof Error?err.message:'Could not load employee records'))
  },[])
  useEffect(()=>{
    if(!form.company_id){setBranches([]);setDepartments([]);return}
    Promise.all([
      api(`/branches?company_id=${form.company_id}`),
      api(`/departments?company_id=${form.company_id}`)
    ]).then(([nextBranches,nextDepartments])=>{
      setBranches(nextBranches)
      setDepartments(nextDepartments)
      setForm(current=>({
        ...current,
        branch_id:nextBranches.some((item:any)=>String(item.id)===current.branch_id)
          ?current.branch_id:String(nextBranches[0]?.id||''),
        department_id:nextDepartments.some((item:any)=>String(item.id)===current.department_id)
          ?current.department_id:String(nextDepartments[0]?.id||'')
      }))
    }).catch(err=>setError(err instanceof Error?err.message:'Could not load branches and departments'))
  },[form.company_id])
  const openAdd=()=>{
    setEditingId(null);setError('');setMenuId(null)
    setForm({employee_no:'',company_id:String(companies[0]?.id||''),branch_id:'',department_id:'',first_name:'',last_name:'',email:'',position:'',employment_type:'Regular',pay_frequency:'Semi-monthly',attendance_tracked:true,monthly_salary:''})
    setOpen(true)
  }
  const openEdit=(employee:Employee)=>{
    setEditingId(employee.id);setError('');setMenuId(null)
    setForm({
      employee_no:employee.employee_no,company_id:String(employee.company_id),
      branch_id:String(employee.branch_id||''),department_id:String(employee.department_id||''),
      first_name:employee.first_name,last_name:employee.last_name,email:employee.email||'',
      position:employee.position,employment_type:employee.employment_type||'Regular',
      pay_frequency:employee.pay_frequency||'Semi-monthly',
      attendance_tracked:employee.attendance_tracked!==false,
      monthly_salary:String(employee.monthly_salary)
    })
    setOpen(true)
  }
  const saveEmployee=async(e:React.FormEvent)=>{
    e.preventDefault();setBusy(true);setError('')
    const payload={
      ...form,company_id:Number(form.company_id),branch_id:Number(form.branch_id),
      department_id:Number(form.department_id),monthly_salary:Number(form.monthly_salary),
      email:form.email.trim()
    }
    try{
      await api(editingId?`/employees/${editingId}`:'/employees',{
        method:editingId?'PUT':'POST',body:JSON.stringify(payload)
      })
      setOpen(false)
      await load()
    }catch(err){setError(err instanceof Error?err.message:'Could not save employee')}
    finally{setBusy(false)}
  }
  const toggleEmployeeStatus=async(employee:Employee)=>{
    const status=employee.status==='Active'?'Inactive':'Active'
    if(!window.confirm(`${status==='Inactive'?'Deactivate':'Reactivate'} ${employee.first_name} ${employee.last_name}?`))return
    setBusy(true);setError('')
    try{
      await api(`/employees/${employee.id}/status`,{method:'PUT',body:JSON.stringify({status})})
      setMenuId(null)
      await load()
    }catch(err){setError(err instanceof Error?err.message:'Could not update employee status')}
    finally{setBusy(false)}
  }
  const removeEmployee=async(employee:Employee)=>{
    if(!window.confirm(`Permanently remove ${employee.first_name} ${employee.last_name}? Employees with linked records must be deactivated instead.`))return
    setBusy(true);setError('')
    try{
      await api(`/employees/${employee.id}`,{method:'DELETE'})
      setMenuId(null)
      await load()
    }catch(err){setError(err instanceof Error?err.message:'Could not remove employee')}
    finally{setBusy(false)}
  }
  const visibleItems=items.filter(employee=>{
    const terms=[employee.employee_no,employee.first_name,employee.last_name,employee.company_name,employee.department_name,employee.position]
    return (!query||terms.join(' ').toLowerCase().includes(query.trim().toLowerCase()))&&
      (!companyFilter||String(employee.company_id)===companyFilter)&&
      (!statusFilter||employee.status===statusFilter)
  })
  const exportPdf=async()=>{
    if(exporting||visibleItems.length===0)return
    setExporting(true);setError('')
    try{
      const [{jsPDF},{default:autoTable}]=await Promise.all([
        import('jspdf'),import('jspdf-autotable')
      ])
      const doc=new jsPDF({orientation:'landscape',unit:'mm',format:'a4'})
      const pageWidth=doc.internal.pageSize.getWidth()
      const pageHeight=doc.internal.pageSize.getHeight()
      const margin=12
      const companyName=companyFilter
        ? companies.find(company=>String(company.id)===companyFilter)?.name||'Selected company'
        : 'All companies'
      const salaryTotal=visibleItems.reduce((sum,employee)=>sum+(employee.monthly_salary||0),0)
      const formatMoney=(amount:number)=>`PHP ${amount.toLocaleString('en-PH',{
        minimumFractionDigits:2,maximumFractionDigits:2
      })}`

      doc.setProperties({title:'Employee Records',subject:'Employee records export'})
      doc.setTextColor(28,48,62)
      doc.setFont('helvetica','bold')
      doc.setFontSize(16)
      doc.text('EMPLOYEE RECORDS',margin,18)
      doc.setFont('helvetica','normal')
      doc.setFontSize(9)
      doc.text(`${companyName}  |  Status: ${statusFilter||'All statuses'}`,margin,26)
      doc.setFontSize(8)
      doc.setTextColor(105,118,128)
      doc.text(`Generated ${new Date().toLocaleDateString()}`,pageWidth-margin,18,{align:'right'})

      const cards=[
        ['Employees',String(visibleItems.length)],
        ['Active',String(visibleItems.filter(employee=>employee.status==='Active').length)],
        ['Inactive',String(visibleItems.filter(employee=>employee.status!=='Active').length)],
        ['Monthly salaries',formatMoney(salaryTotal)]
      ]
      const cardGap=4
      const cardWidth=(pageWidth-margin*2-cardGap*(cards.length-1))/cards.length
      cards.forEach(([label,value],index)=>{
        const x=margin+index*(cardWidth+cardGap)
        doc.setFillColor(244,247,249)
        doc.setDrawColor(225,231,235)
        doc.roundedRect(x,32,cardWidth,16,2,2,'FD')
        doc.setFontSize(7)
        doc.setTextColor(105,118,128)
        doc.text(label,x+3,38)
        doc.setFont('helvetica','bold')
        doc.setFontSize(9)
        doc.setTextColor(28,48,62)
        doc.text(value,x+3,44)
        doc.setFont('helvetica','normal')
      })

      autoTable(doc,{
        startY:53,
        margin:{left:margin,right:margin,bottom:15},
        head:[['Employee ID','Employee','Company','Branch','Department','Position','Employment type','Pay frequency','Attendance','Email','Monthly salary','Status']],
        body:visibleItems.map(employee=>[
          employee.employee_no,
          `${employee.first_name} ${employee.last_name}`,
          employee.company_name||'—',
          employee.branch_name||'—',
          employee.department_name||'—',
          employee.position||'—',
          employee.employment_type||'—',
          employee.pay_frequency==='Weekly'?'Weekly':'Every 15 days',
          employee.attendance_tracked?'Biometric':'Not tracked',
          employee.email||'—',
          formatMoney(employee.monthly_salary||0),
          employee.status
        ]),
        theme:'grid',
        styles:{font:'helvetica',fontSize:7,cellPadding:2,textColor:[44,55,64],lineColor:[220,227,232],lineWidth:0.1},
        headStyles:{fillColor:[23,106,153],textColor:[255,255,255],fontStyle:'bold'},
        alternateRowStyles:{fillColor:[246,249,251]},
        horizontalPageBreak:true,
        horizontalPageBreakRepeat:[0,1]
      })

      const pageCount=doc.getNumberOfPages()
      for(let page=1;page<=pageCount;page++){
        doc.setPage(page)
        doc.setFont('helvetica','normal')
        doc.setFontSize(8)
        doc.setTextColor(105,118,128)
        doc.text('Confidential employee information',margin,pageHeight-7)
        doc.text(`Page ${page} of ${pageCount}`,pageWidth-margin,pageHeight-7,{align:'right'})
      }

      const slug=(value:string)=>value.toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'')||'all'
      doc.save(`employee-records-${slug(companyName)}-${slug(statusFilter||'all-statuses')}.pdf`)
    }catch(err){
      setError(err instanceof Error?`Could not export employee records PDF: ${err.message}`:'Could not export employee records PDF')
    }finally{
      setExporting(false)
    }
  }
  return <>
    <PageHeader title="Employees" subtitle="Manage employee records, compensation and assignments." action={<div className="button-row"><button type="button" className="outline-btn" disabled={exporting||visibleItems.length===0} onClick={exportPdf}><Download size={15}/>{exporting?'Preparing PDF...':'Export PDF'}</button><button className="primary-btn" onClick={openAdd}><Plus size={17}/> Add employee</button></div>}/>
    {error&&<div className="attendance-alert error" role="alert">{error}</div>}
    <div className="table-card"><div className="table-toolbar"><div className="search compact"><Search size={16}/><input placeholder="Search employees..." value={query} onChange={e=>setQuery(e.target.value)}/></div><button className="outline-btn" onClick={()=>setFiltersOpen(!filtersOpen)}>Filters</button></div>
      {filtersOpen&&<div className="employee-filters">
        <label>Company<select value={companyFilter} onChange={e=>setCompanyFilter(e.target.value)}><option value="">All companies</option>{companies.map(company=><option key={company.id} value={company.id}>{company.name}</option>)}</select></label>
        <label>Status<select value={statusFilter} onChange={e=>setStatusFilter(e.target.value)}><option value="">All statuses</option><option value="Active">Active</option><option value="Inactive">Inactive</option></select></label>
        <button className="outline-btn" onClick={()=>{setCompanyFilter('');setStatusFilter('')}}>Clear filters</button>
      </div>}
      <table><thead><tr><th>Employee</th><th>Company</th><th>Department</th><th>Position</th><th>Pay frequency</th><th>Attendance</th><th>Monthly salary</th><th>Status</th><th/></tr></thead><tbody>{visibleItems.map(e=><tr key={e.id}><td><div className="employee-cell"><div className="avatar blue">{e.first_name?.[0]||''}{e.last_name?.[0]||''}</div><div><strong>{e.first_name} {e.last_name}</strong><span>{e.employee_no}</span></div></div></td><td>{e.company_name}</td><td>{e.department_name}</td><td>{e.position}</td><td>{e.pay_frequency==='Weekly'?'Weekly':'Every 15 days'}</td><td>{e.attendance_tracked?'Biometric':'Not tracked'}</td><td>{peso(e.monthly_salary)}</td><td><span className={`status ${e.status==='Active'?'active':'review'}`}>{e.status}</span></td><td className="employee-actions"><button type="button" className="icon-btn" aria-label={`Actions for ${e.first_name} ${e.last_name}`} onClick={()=>setMenuId(menuId===e.id?null:e.id)}><MoreHorizontal size={18}/></button>{menuId===e.id&&<div className="employee-menu"><button type="button" onClick={()=>openEdit(e)}>Edit details</button><button type="button" disabled={busy} onClick={()=>toggleEmployeeStatus(e)}>{e.status==='Active'?'Deactivate':'Reactivate'}</button><button type="button" className="text-danger" disabled={busy} onClick={()=>removeEmployee(e)}>Remove employee</button></div>}</td></tr>)}</tbody></table>
      {visibleItems.length===0&&<p className="empty-note">No employees match your search or filters.</p>}
    </div>
    {open&&<div className="modal-backdrop"><form className="modal wide" onSubmit={saveEmployee}><h2>{editingId?'Edit employee':'Add employee'}</h2><div className="form-grid">
      <label>Employee ID<input required value={form.employee_no} onChange={e=>setForm({...form,employee_no:e.target.value})}/></label>
      <label>Company<select required value={form.company_id} onChange={e=>setForm({...form,company_id:e.target.value})}><option value="">Select company</option>{companies.map(company=><option key={company.id} value={company.id}>{company.name}</option>)}</select></label>
      <label>First name<input required value={form.first_name} onChange={e=>setForm({...form,first_name:e.target.value})}/></label>
      <label>Last name<input required value={form.last_name} onChange={e=>setForm({...form,last_name:e.target.value})}/></label>
      <label>Email (optional)<input type="email" value={form.email} onChange={e=>setForm({...form,email:e.target.value})}/></label>
      <label>Position<input required value={form.position} onChange={e=>setForm({...form,position:e.target.value})}/></label>
      <label>Employment type<input required value={form.employment_type} onChange={e=>setForm({...form,employment_type:e.target.value})}/></label>
      <label>Pay frequency<select value={form.pay_frequency} onChange={e=>setForm({...form,pay_frequency:e.target.value})}><option value="Weekly">Weekly</option><option value="Semi-monthly">Every 15 days</option></select></label>
      <label>Attendance tracking<select value={form.attendance_tracked?'true':'false'} onChange={e=>setForm({...form,attendance_tracked:e.target.value==='true'})}><option value="true">Biometric</option><option value="false">Not tracked</option></select></label>
      <label>Department<select required value={form.department_id} onChange={e=>setForm({...form,department_id:e.target.value})}><option value="">Select department</option>{departments.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <label>Branch<select required value={form.branch_id} onChange={e=>setForm({...form,branch_id:e.target.value})}><option value="">Select branch</option>{branches.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <label>Monthly salary<input required type="number" min="0.01" step="0.01" value={form.monthly_salary} onChange={e=>setForm({...form,monthly_salary:e.target.value})}/></label>
    </div><p className="employee-pay-frequency-note">Salary is entered monthly; payroll calculates the selected pay cycle. Not-tracked employees still receive scheduled pay, with attendance values shown as Not tracked.</p>{error&&<div className="form-error" role="alert">{error}</div>}<div className="modal-actions"><button type="button" className="outline-btn" disabled={busy} onClick={()=>setOpen(false)}>Cancel</button><button className="primary-btn" disabled={busy}>{busy?'Saving...':editingId?'Save changes':'Create employee'}</button></div></form></div>}
  </>
}

function Payroll(){
  const [periods,setPeriods]=useState<any[]>([])
  const [companies,setCompanies]=useState<Company[]>([])
  const [runs,setRuns]=useState<PayrollRun[]>([])
  const [selected,setSelected]=useState<number>()
  const [busy,setBusy]=useState(false)
  const [exporting,setExporting]=useState(false)
  const [periodSaving,setPeriodSaving]=useState(false)
  const [periodFormOpen,setPeriodFormOpen]=useState(false)
  const [error,setError]=useState('')
  const [expandedRunId,setExpandedRunId]=useState<number|null>(null)
  const [periodForm,setPeriodForm]=useState({company_id:'',name:'',start_date:'',end_date:'',frequency:'Semi-monthly'})
  const selectedPeriod=periods.find(period=>period.id===selected)
  const load=async(preferredPeriodId?:number)=>{
    const ps=await api('/payroll/periods');setPeriods(ps)
    const period=ps.find((item:any)=>item.id===preferredPeriodId)||
      ps.find((item:any)=>item.id===selected)||ps[0]
    if(period){setSelected(period.id);setRuns(await api(`/payroll/runs?period_id=${period.id}`))}
    else{setSelected(undefined);setRuns([])}
  }
  useEffect(()=>{
    load().catch(err=>setError(err instanceof Error?err.message:'Could not load payroll periods'))
    api('/companies').then(setCompanies).catch(err=>setError(err instanceof Error?err.message:'Could not load companies'))
  },[])
  const openNewPeriod=()=>{
    setError('')
    setPeriodForm({
      company_id:String(companies[0]?.id||''),name:'',start_date:'',end_date:'',
      frequency:'Semi-monthly'
    })
    setPeriodFormOpen(true)
  }
  const createPeriod=async(event:React.FormEvent)=>{
    event.preventDefault()
    if(periodForm.end_date<periodForm.start_date){
      setError('Payroll period end date must be on or after its start date.')
      return
    }
    setPeriodSaving(true);setError('')
    try{
      const created=await api('/payroll/periods',{
        method:'POST',
        body:JSON.stringify({...periodForm,company_id:Number(periodForm.company_id)})
      })
      setPeriodFormOpen(false)
      await load(created.id)
    }catch(err){
      setError(err instanceof Error?err.message:'Could not create payroll period')
    }finally{
      setPeriodSaving(false)
    }
  }
  const selectPeriod=async(period:any)=>{
    setSelected(period.id);setRuns([]);setError('')
    try{setRuns(await api(`/payroll/runs?period_id=${period.id}`))}
    catch(err){setError(err instanceof Error?err.message:'Could not load payroll register')}
  }
  const markFinalized=(periodId:number)=>{
    setPeriods(current=>current.map(period=>period.id===periodId?{...period,status:'Finalized'}:period))
    setRuns(current=>current.map(run=>({...run,status:'Finalized'})))
  }
  const process=async()=>{
    if(!selected||busy||selectedPeriod?.status==='Finalized')return
    setBusy(true);setError('')
    try{
      await api(`/payroll/process/${selected}`,{method:'POST'})
      await load()
    }catch(err){
      const message=err instanceof Error?err.message:'Could not process payroll'
      setError(message)
      if(message==='Finalized payroll is locked and cannot be recalculated.')markFinalized(selected)
    }finally{setBusy(false)}
  }
  const finalize=async()=>{
    if(!selected||busy||selectedPeriod?.status==='Finalized')return
    setBusy(true);setError('')
    try{await api(`/payroll/finalize/${selected}`,{method:'POST'});await load()}
    catch(err){
      const message=err instanceof Error?err.message:'Could not finalize payroll'
      setError(message)
      if(message==='Payroll period is already finalized.')markFinalized(selected)
    }finally{setBusy(false)}
  }
  const exportPdf=async()=>{
    if(!selectedPeriod||runs.length===0)return
    setError('');setExporting(true)
    try{
      const [{jsPDF},{default:autoTable}]=await Promise.all([
        import('jspdf'),import('jspdf-autotable')
      ])
      const doc=new jsPDF({orientation:'landscape',unit:'mm',format:'a4'})
      const pageWidth=doc.internal.pageSize.getWidth()
      const pageHeight=doc.internal.pageSize.getHeight()
      const margin=14
      const companyName=runs[0].company_name||'Company'
      const totals=runs.reduce((sum,run)=>({
        gross:sum.gross+(run.gross_pay||0),
        deductions:sum.deductions+(run.total_deductions||0),
        net:sum.net+(run.net_pay||0)
      }),{gross:0,deductions:0,net:0})
      const formatMoney=(amount:number)=>`PHP ${amount.toLocaleString('en-PH',{
        minimumFractionDigits:2,maximumFractionDigits:2
      })}`

      doc.setProperties({title:`Payroll Register - ${selectedPeriod.name}`,subject:'Payroll register'})
      doc.setTextColor(28,48,62)
      doc.setFont('helvetica','bold')
      doc.setFontSize(16)
      doc.text(companyName,margin,17,{maxWidth:pageWidth-100})
      doc.setFontSize(10)
      doc.text('PAYROLL REGISTER',margin,25)
      doc.setFont('helvetica','normal')
      doc.setFontSize(9)
      doc.text(`${selectedPeriod.name}  |  ${selectedPeriod.start_date} to ${selectedPeriod.end_date}`,margin,32)
      doc.text(`Status: ${selectedPeriod.status}`,pageWidth-margin,32,{align:'right'})
      doc.setFontSize(8)
      doc.setTextColor(105,118,128)
      doc.text(`Generated ${new Date().toLocaleDateString()}`,pageWidth-margin,17,{align:'right'})

      const cards=[
        ['Employees',String(runs.length)],
        ['Gross pay',formatMoney(totals.gross)],
        ['Deductions',formatMoney(totals.deductions)],
        ['Net pay',formatMoney(totals.net)]
      ]
      const cardGap=4
      const cardWidth=(pageWidth-margin*2-cardGap*(cards.length-1))/cards.length
      cards.forEach(([label,value],index)=>{
        const x=margin+index*(cardWidth+cardGap)
        doc.setFillColor(244,247,249)
        doc.setDrawColor(225,231,235)
        doc.roundedRect(x,38,cardWidth,16,2,2,'FD')
        doc.setFontSize(7)
        doc.setTextColor(105,118,128)
        doc.text(label,x+3,44)
        doc.setFont('helvetica','bold')
        doc.setFontSize(9)
        doc.setTextColor(28,48,62)
        doc.text(value,x+3,50)
        doc.setFont('helvetica','normal')
      })

      autoTable(doc,{
        startY:59,
        margin:{left:margin,right:margin,bottom:15},
        head:[['Employee ID','Employee','Days','Late (min)','Undertime (min)','OT (min)','Gross Pay','Deductions','Net Pay','Status']],
        body:runs.map(run=>[
          run.employee_no,
          `${run.first_name} ${run.last_name}`,
          run.attendance_tracked?String(run.attendance_days||0):'Not tracked',
          run.attendance_tracked?String(run.late_minutes||0):'Not tracked',
          run.attendance_tracked?String(run.undertime_minutes||0):'Not tracked',
          run.attendance_tracked?String(run.overtime_minutes||0):'Not tracked',
          formatMoney(run.gross_pay||0),
          formatMoney(run.total_deductions||0),
          formatMoney(run.net_pay||0),
          run.status
        ]),
        theme:'grid',
        styles:{font:'helvetica',fontSize:7,cellPadding:2,textColor:[44,55,64],lineColor:[220,227,232],lineWidth:0.1},
        headStyles:{fillColor:[23,106,153],textColor:[255,255,255],fontStyle:'bold'},
        alternateRowStyles:{fillColor:[246,249,251]},
        columnStyles:{
          0:{cellWidth:23},1:{cellWidth:45},2:{cellWidth:16,halign:'center'},
          3:{cellWidth:18,halign:'right'},4:{cellWidth:21,halign:'right'},
          5:{cellWidth:17,halign:'right'},6:{cellWidth:30,halign:'right'},
          7:{cellWidth:30,halign:'right'},8:{cellWidth:30,halign:'right'},
          9:{cellWidth:21,halign:'center'}
        }
      })

      const pageCount=doc.getNumberOfPages()
      for(let page=1;page<=pageCount;page++){
        doc.setPage(page)
        doc.setFont('helvetica','normal')
        doc.setFontSize(8)
        doc.setTextColor(105,118,128)
        doc.text('Confidential payroll information',margin,pageHeight-7)
        doc.text(`Page ${page} of ${pageCount}`,pageWidth-margin,pageHeight-7,{align:'right'})
      }

      const periodSlug=String(selectedPeriod.name||`period-${selected}`).toLowerCase()
        .replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'')||`period-${selected}`
      doc.save(`payroll-register-${periodSlug}.pdf`)
    }catch(err){
      setError(err instanceof Error?`Could not export payroll PDF: ${err.message}`:'Could not export payroll PDF')
    }finally{
      setExporting(false)
    }
  }
  return <>
    <PageHeader title="Payroll" subtitle="Prepare, review and finalize payroll periods." action={<div className="button-row"><button type="button" className="outline-btn" disabled={periodSaving||companies.length===0} onClick={openNewPeriod}><Plus size={15}/>New pay period</button><button className="outline-btn" disabled={busy||!selected||selectedPeriod?.status==='Finalized'} onClick={process}>{busy?'Working...':'Process payroll'}</button><button className="primary-btn" disabled={busy||!selected||selectedPeriod?.status==='Finalized'} onClick={finalize}><CheckCircle2 size={16}/>{selectedPeriod?.status==='Finalized'?'Finalized':busy?'Finalizing...':'Finalize'}</button></div>}/>
    {error&&<div className="attendance-alert error" role="alert">{error}</div>}
    <div className="payroll-layout"><aside className="period-list"><h3>Payroll periods</h3>{periods.map(p=><button key={p.id} className={selected===p.id?'selected':''} onClick={()=>selectPeriod(p)}><span>{p.name}</span><small>{p.frequency==='Semi-monthly'?'Every 15 days':p.frequency} · {p.status}</small></button>)}</aside>
      <div className="table-card payroll-table"><div className="table-toolbar"><div><h3>Payroll register</h3><p>{runs.length} employees</p></div><button type="button" className="outline-btn" disabled={busy||exporting||runs.length===0} onClick={exportPdf}><Download size={15}/>{exporting?'Preparing PDF...':'Export PDF'}</button></div>
        <table><thead><tr><th>Employee</th><th>Attendance days</th><th>Late</th><th>Undertime</th><th>Overtime</th><th>Gross pay</th><th>Deductions</th><th>Net pay</th><th>Punches</th><th>Status</th></tr></thead><tbody>{runs.map(r=><Fragment key={r.id}><tr><td><strong>{r.first_name} {r.last_name}</strong><span className="subtext">{r.employee_no}</span></td><td>{r.attendance_tracked?r.attendance_days||0:'Not tracked'}</td><td>{r.attendance_tracked?`${r.late_minutes||0} min`:'Not tracked'}</td><td>{r.attendance_tracked?`${r.undertime_minutes||0} min`:'Not tracked'}</td><td>{r.attendance_tracked?`${r.overtime_minutes||0} min${r.overtime_pay?` · ${peso(r.overtime_pay)}`:''}`:'Not tracked'}</td><td>{peso(r.gross_pay)}</td><td>{peso(r.total_deductions)}</td><td><strong>{peso(r.net_pay)}</strong></td><td>{!r.attendance_tracked?'Not tracked':r.attendance_records?.length?<button type="button" className="outline-btn" onClick={()=>setExpandedRunId(expandedRunId===r.id?null:r.id)}>{expandedRunId===r.id?'Hide':'View'} ({r.attendance_records.length})</button>:'None'}</td><td><span className="status active">{r.status}</span></td></tr>{expandedRunId===r.id&&<tr className="payroll-attendance-detail"><td colSpan={10}><strong>Clock records</strong><table><thead><tr><th>Work date</th><th>Clock in</th><th>Clock out</th><th>Hours</th><th>Attendance status</th></tr></thead><tbody>{r.attendance_records?.map((record,index)=><tr key={`${record.work_date}-${index}`}><td>{record.work_date}</td><td>{record.time_in||'—'}</td><td>{record.time_out||'—'}</td><td>{record.hours_worked==null?'—':`${record.hours_worked}h`}</td><td>{record.status}</td></tr>)}</tbody></table></td></tr>}</Fragment>)}</tbody></table>
      </div>
    </div>
    {periodFormOpen&&<div className="modal-backdrop"><form className="modal wide" onSubmit={createPeriod}><h2>Create payroll period</h2><p className="period-helper">Only active employees assigned to this pay frequency will be included when payroll is processed.</p><div className="form-grid">
      <label>Company<select required value={periodForm.company_id} onChange={event=>setPeriodForm({...periodForm,company_id:event.target.value})}><option value="">Select company</option>{companies.map(company=><option key={company.id} value={company.id}>{company.name}</option>)}</select></label>
      <label>Period name<input required value={periodForm.name} onChange={event=>setPeriodForm({...periodForm,name:event.target.value})} placeholder="e.g. Week of January 4"/></label>
      <label>Pay frequency<select value={periodForm.frequency} onChange={event=>setPeriodForm({...periodForm,frequency:event.target.value})}><option value="Weekly">Weekly</option><option value="Semi-monthly">Every 15 days</option></select></label>
      <label>Start date<input required type="date" value={periodForm.start_date} onChange={event=>setPeriodForm({...periodForm,start_date:event.target.value})}/></label>
      <label>End date<input required type="date" min={periodForm.start_date||undefined} value={periodForm.end_date} onChange={event=>setPeriodForm({...periodForm,end_date:event.target.value})}/></label>
    </div>{error&&<div className="form-error" role="alert">{error}</div>}<div className="modal-actions"><button type="button" className="outline-btn" disabled={periodSaving} onClick={()=>setPeriodFormOpen(false)}>Cancel</button><button className="primary-btn" disabled={periodSaving}>{periodSaving?'Creating...':'Create period'}</button></div></form></div>}
  </>
}

type FinancialReportKind = 'consolidated'|'register'|'statutory'
type FinancialReportGroup = {
  key:string
  companyName:string
  periodName:string
  status:string
  employees:number
  gross:number
  deductions:number
  net:number
  sss:number
  philhealth:number
  pagibig:number
  withholdingTax:number
}

function FinancialReports(){
  const [companies,setCompanies]=useState<Company[]>([])
  const [periods,setPeriods]=useState<PayrollPeriod[]>([])
  const [runs,setRuns]=useState<PayrollRun[]>([])
  const [companyFilter,setCompanyFilter]=useState('')
  const [periodFilter,setPeriodFilter]=useState('')
  const [report,setReport]=useState<FinancialReportKind>('consolidated')
  const [loading,setLoading]=useState(true)
  const [exporting,setExporting]=useState(false)
  const [error,setError]=useState('')

  const load=async()=>{
    setLoading(true);setError('')
    try{
      const [companyData,periodData,runData]=await Promise.all([
        api('/companies'),api('/payroll/periods'),api('/payroll/runs')
      ])
      setCompanies(companyData)
      setPeriods(periodData)
      setRuns(runData)
    }catch(err){
      setError(err instanceof Error?err.message:'Could not load financial reports')
    }finally{
      setLoading(false)
    }
  }
  useEffect(()=>{void load()},[])

  const companyById=new Map(companies.map(company=>[company.id,company.name]))
  const periodById=new Map(periods.map(period=>[period.id,period]))
  const visibleRuns=runs.filter(run=>
    (!companyFilter||String(run.company_id)===companyFilter)&&
    (!periodFilter||String(run.period_id)===periodFilter)
  )
  const grossTotal=visibleRuns.reduce((sum,run)=>sum+(run.gross_pay||0),0)
  const deductionTotal=visibleRuns.reduce((sum,run)=>sum+(run.total_deductions||0),0)
  const netTotal=visibleRuns.reduce((sum,run)=>sum+(run.net_pay||0),0)
  const employeeCount=new Set(visibleRuns.map(run=>`${run.company_id}:${run.employee_no}`)).size
  const groupMap=new Map<string,FinancialReportGroup>()
  for(const run of visibleRuns){
    const key=`${run.company_id}:${run.period_id}`
    const period=periodById.get(run.period_id)
    let group=groupMap.get(key)
    if(!group){
      group={
        key,
        companyName:run.company_name||companyById.get(run.company_id)||'Company',
        periodName:run.period_name||period?.name||`Period ${run.period_id}`,
        status:period?.status||run.status,
        employees:0,gross:0,deductions:0,net:0,sss:0,philhealth:0,pagibig:0,withholdingTax:0
      }
      groupMap.set(key,group)
    }
    group.employees+=1
    group.gross+=run.gross_pay||0
    group.deductions+=run.total_deductions||0
    group.net+=run.net_pay||0
    group.sss+=run.sss||0
    group.philhealth+=run.philhealth||0
    group.pagibig+=run.pagibig||0
    group.withholdingTax+=run.withholding_tax||0
  }
  const groups=[...groupMap.values()].sort((a,b)=>a.periodName.localeCompare(b.periodName)||a.companyName.localeCompare(b.companyName))
  const reportTitle=report==='register'?'Payroll register':report==='statutory'?'Statutory summary':'Consolidated payroll'
  const reportHeaders=report==='register'
    ? ['Pay period','Company','Employee ID','Employee','Basic pay','Overtime pay','Gross pay','SSS','PhilHealth','Pag-IBIG','Withholding tax','Loan deductions','Total deductions','Net pay','Status']
    :report==='statutory'
      ? ['Company','Pay period','Payroll entries','SSS','PhilHealth','Pag-IBIG','Withholding tax','Total statutory remittances']
      : ['Company','Pay period','Payroll entries','Gross pay','Total deductions','Net pay','Status']
  const formatPdfMoney=(amount:number)=>`PHP ${amount.toLocaleString('en-PH',{
    minimumFractionDigits:2,maximumFractionDigits:2
  })}`
  const reportRows=report==='register'
    ? visibleRuns.map(run=>[
        run.period_name||periodById.get(run.period_id)?.name||`Period ${run.period_id}`,
        run.company_name||companyById.get(run.company_id)||'Company',
        run.employee_no,`${run.first_name} ${run.last_name}`,
        formatPdfMoney(run.basic_pay||0),formatPdfMoney(run.overtime_pay||0),formatPdfMoney(run.gross_pay||0),
        formatPdfMoney(run.sss||0),formatPdfMoney(run.philhealth||0),formatPdfMoney(run.pagibig||0),formatPdfMoney(run.withholding_tax||0),
        formatPdfMoney(run.loan_deductions||0),formatPdfMoney(run.total_deductions||0),formatPdfMoney(run.net_pay||0),run.status
      ])
    :report==='statutory'
      ? groups.map(group=>[
          group.companyName,group.periodName,String(group.employees),
          formatPdfMoney(group.sss),formatPdfMoney(group.philhealth),formatPdfMoney(group.pagibig),formatPdfMoney(group.withholdingTax),
          formatPdfMoney(group.sss+group.philhealth+group.pagibig+group.withholdingTax)
        ])
      :groups.map(group=>[
          group.companyName,group.periodName,String(group.employees),
          formatPdfMoney(group.gross),formatPdfMoney(group.deductions),formatPdfMoney(group.net),group.status
        ])
  const exportPdf=async()=>{
    if(exporting||visibleRuns.length===0)return
    setExporting(true);setError('')
    try{
      const [{jsPDF},{default:autoTable}]=await Promise.all([
        import('jspdf'),import('jspdf-autotable')
      ])
      const doc=new jsPDF({orientation:'landscape',unit:'mm',format:'a4'})
      const pageWidth=doc.internal.pageSize.getWidth()
      const pageHeight=doc.internal.pageSize.getHeight()
      const margin=12
      const companyName=companyFilter?companyById.get(Number(companyFilter))||'Selected company':'All companies'
      const selectedPeriod=periodFilter?periodById.get(Number(periodFilter)):undefined
      const periodName=selectedPeriod
        ? `${selectedPeriod.name} (${selectedPeriod.start_date} to ${selectedPeriod.end_date})`
        : 'All pay periods'
      doc.setProperties({title:`Financial Report - ${reportTitle}`,subject:reportTitle})
      doc.setTextColor(28,48,62)
      doc.setFont('helvetica','bold')
      doc.setFontSize(16)
      doc.text('FINANCIAL REPORT',margin,17)
      doc.setFontSize(10)
      doc.text(reportTitle.toUpperCase(),margin,25)
      doc.setFont('helvetica','normal')
      doc.setFontSize(8)
      doc.text(`${companyName}  |  ${periodName}`,margin,32,{maxWidth:pageWidth-margin*2-45})
      doc.setTextColor(105,118,128)
      doc.text(`Generated ${new Date().toLocaleDateString()}`,pageWidth-margin,17,{align:'right'})

      const cards=[
        ['Employees',String(employeeCount)],
        ['Gross payroll',formatPdfMoney(grossTotal)],
        ['Total deductions',formatPdfMoney(deductionTotal)],
        ['Net payroll',formatPdfMoney(netTotal)]
      ]
      const cardGap=4
      const cardWidth=(pageWidth-margin*2-cardGap*(cards.length-1))/cards.length
      cards.forEach(([label,value],index)=>{
        const x=margin+index*(cardWidth+cardGap)
        doc.setFillColor(244,247,249)
        doc.setDrawColor(225,231,235)
        doc.roundedRect(x,38,cardWidth,16,2,2,'FD')
        doc.setFontSize(7)
        doc.setTextColor(105,118,128)
        doc.text(label,x+3,44)
        doc.setFont('helvetica','bold')
        doc.setFontSize(9)
        doc.setTextColor(28,48,62)
        doc.text(value,x+3,50)
        doc.setFont('helvetica','normal')
      })

      autoTable(doc,{
        startY:59,
        margin:{left:margin,right:margin,bottom:15},
        head:[reportHeaders],
        body:reportRows,
        theme:'grid',
        styles:{font:'helvetica',fontSize:report==='register'?6:8,cellPadding:2,textColor:[44,55,64],lineColor:[220,227,232],lineWidth:0.1},
        headStyles:{fillColor:[23,106,153],textColor:[255,255,255],fontStyle:'bold'},
        alternateRowStyles:{fillColor:[246,249,251]},
        horizontalPageBreak:report==='register',
        horizontalPageBreakRepeat:report==='register'?[0,1]:[]
      })

      const pageCount=doc.getNumberOfPages()
      for(let page=1;page<=pageCount;page++){
        doc.setPage(page)
        doc.setFont('helvetica','normal')
        doc.setFontSize(8)
        doc.setTextColor(105,118,128)
        doc.text('Confidential financial information',margin,pageHeight-7)
        doc.text(`Page ${page} of ${pageCount}`,pageWidth-margin,pageHeight-7,{align:'right'})
      }

      const slug=(value:string)=>value.toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'')||'all'
      doc.save(`financial-${slug(report)}-${slug(companyName)}-${slug(selectedPeriod?.name||'all-periods')}.pdf`)
    }catch(err){
      setError(err instanceof Error?`Could not export financial report PDF: ${err.message}`:'Could not export financial report PDF')
    }finally{
      setExporting(false)
    }
  }

  return <>
    <PageHeader title="Financial Reports" subtitle="Generate payroll registers, statutory summaries and consolidated reports." action={
      <div className="button-row">
        <button type="button" className="outline-btn" disabled={loading} onClick={()=>void load()}><History size={15}/>{loading?'Loading...':'Refresh'}</button>
        <button type="button" className="primary-btn" disabled={loading||exporting||visibleRuns.length===0} onClick={exportPdf}><Download size={15}/>{exporting?'Preparing PDF...':'Export PDF'}</button>
      </div>
    }/>
    {error&&<div className="attendance-alert error" role="alert">{error}</div>}
    <section className="reports-filters" aria-label="Report filters">
      <label>Company
        <select value={companyFilter} onChange={event=>{setCompanyFilter(event.target.value);setPeriodFilter('')}}>
          <option value="">All companies</option>
          {companies.map(company=><option key={company.id} value={company.id}>{company.name}</option>)}
        </select>
      </label>
      <label>Pay period
        <select value={periodFilter} onChange={event=>setPeriodFilter(event.target.value)}>
          <option value="">All periods</option>
          {periods.filter(period=>!companyFilter||String(period.company_id)===companyFilter).map(period=>
            <option key={period.id} value={period.id}>
              {companyById.get(period.company_id)||'Company'} · {period.name}
            </option>
          )}
        </select>
      </label>
      <div className="reports-filter-note">{visibleRuns.length} payroll record{visibleRuns.length===1?'':'s'} in selection</div>
    </section>
    <div className="stats-grid reports-stats">
      <div className="stat-card"><span>Employees</span><strong>{employeeCount}</strong><small>In selected report range</small></div>
      <div className="stat-card"><span>Gross payroll</span><strong>{peso(grossTotal)}</strong><small>Before deductions</small></div>
      <div className="stat-card"><span>Total deductions</span><strong>{peso(deductionTotal)}</strong><small>All payroll deductions</small></div>
      <div className="stat-card"><span>Net payroll</span><strong>{peso(netTotal)}</strong><small>Take-home pay</small></div>
    </div>
    <section className="panel reports-panel">
      <div className="reports-heading">
        <div><h2>{reportTitle}</h2><p>Based on saved payroll records; no figures are estimated.</p></div>
        <div className="reports-tabs" role="group" aria-label="Report type">
          <button type="button" className={report==='consolidated'?'selected':''} onClick={()=>setReport('consolidated')}>Consolidated</button>
          <button type="button" className={report==='register'?'selected':''} onClick={()=>setReport('register')}>Payroll register</button>
          <button type="button" className={report==='statutory'?'selected':''} onClick={()=>setReport('statutory')}>Statutory</button>
        </div>
      </div>
      {loading?<div className="loading reports-loading">Loading payroll data...</div>
      :visibleRuns.length===0?<div className="reports-empty"><ReceiptText size={28}/><strong>No payroll records for these filters</strong><span>Process a payroll period first, then refresh this report.</span></div>
      :<div className="reports-table-scroll">
        {report==='register'
          ? <table><thead><tr><th>Pay period</th><th>Employee</th><th>Basic pay</th><th>Overtime</th><th>Gross pay</th><th>SSS</th><th>PhilHealth</th><th>Pag-IBIG</th><th>Tax</th><th>Loans</th><th>Deductions</th><th>Net pay</th></tr></thead>
            <tbody>{visibleRuns.map(run=><tr key={run.id}><td>{run.period_name||periodById.get(run.period_id)?.name||`Period ${run.period_id}`}<span className="subtext">{run.company_name||companyById.get(run.company_id)}</span></td><td><strong>{run.first_name} {run.last_name}</strong><span className="subtext">{run.employee_no}</span></td><td>{peso(run.basic_pay||0)}</td><td>{peso(run.overtime_pay||0)}</td><td>{peso(run.gross_pay||0)}</td><td>{peso(run.sss||0)}</td><td>{peso(run.philhealth||0)}</td><td>{peso(run.pagibig||0)}</td><td>{peso(run.withholding_tax||0)}</td><td>{peso(run.loan_deductions||0)}</td><td>{peso(run.total_deductions||0)}</td><td><strong>{peso(run.net_pay||0)}</strong></td></tr>)}</tbody>
          </table>
          :report==='statutory'
            ? <table><thead><tr><th>Company</th><th>Pay period</th><th>Payroll entries</th><th>SSS</th><th>PhilHealth</th><th>Pag-IBIG</th><th>Withholding tax</th><th>Total remittances</th></tr></thead>
              <tbody>{groups.map(group=><tr key={group.key}><td>{group.companyName}</td><td>{group.periodName}</td><td>{group.employees}</td><td>{peso(group.sss)}</td><td>{peso(group.philhealth)}</td><td>{peso(group.pagibig)}</td><td>{peso(group.withholdingTax)}</td><td><strong>{peso(group.sss+group.philhealth+group.pagibig+group.withholdingTax)}</strong></td></tr>)}</tbody>
            </table>
            : <table><thead><tr><th>Company</th><th>Pay period</th><th>Payroll entries</th><th>Gross pay</th><th>Total deductions</th><th>Net pay</th><th>Status</th></tr></thead>
              <tbody>{groups.map(group=><tr key={group.key}><td>{group.companyName}</td><td>{group.periodName}</td><td>{group.employees}</td><td>{peso(group.gross)}</td><td>{peso(group.deductions)}</td><td><strong>{peso(group.net)}</strong></td><td><span className="status active">{group.status}</span></td></tr>)}</tbody>
            </table>}
      </div>}
    </section>
  </>
}

function BiometricAttendance(){
  const [companies,setCompanies]=useState<Company[]>([])
  const [companyId,setCompanyId]=useState('1')
  const [branches,setBranches]=useState<any[]>([])
  const [departments,setDepartments]=useState<any[]>([])
  const [history,setHistory]=useState<AttendanceImport[]>([])
  const [batch,setBatch]=useState<AttendanceImport|null>(null)
  const [file,setFile]=useState<File|null>(null)
  const [columnInfo,setColumnInfo]=useState<any>(null)
  const [columnMapping,setColumnMapping]=useState<Record<string,string>>({})
  const [candidateForms,setCandidateForms]=useState<Record<string,Record<string,string>>>({})
  const [candidateUnits,setCandidateUnits]=useState<Record<string,{branches:any[];departments:any[]}>>({})
  const [candidateErrors,setCandidateErrors]=useState<Record<string,string>>({})
  const [policy,setPolicy]=useState<any>({shift_start:'',shift_end:'',break_minutes:0,grace_minutes:0,workdays:[],standard_daily_hours:'',overtime_multiplier:'',monthly_working_days:''})
  const [summary,setSummary]=useState<any>(null)
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const [notice,setNotice]=useState('')
  const [statusFilter,setStatusFilter]=useState('')
  const [employeeFilter,setEmployeeFilter]=useState('')
  const [startFilter,setStartFilter]=useState('')
  const [endFilter,setEndFilter]=useState('')
  const [rowOriginalTimes,setRowOriginalTimes]=useState<Record<number,{time_in:string|null;time_out:string|null}>>({})

  const loadHistory=async()=>{
    const data=await api('/attendance/imports')
    setHistory(data)
  }
  useEffect(()=>{
    api('/companies').then(setCompanies).catch(err=>setError(err.message))
    loadHistory().catch(err=>setError(err.message))
  },[])
  useEffect(()=>{
    if(!companyId)return
    Promise.all([
      api(`/branches?company_id=${companyId}`),
      api(`/departments?company_id=${companyId}`),
      api(`/attendance/policies/${companyId}`),
      api(`/attendance/summary?company_id=${companyId}`)
    ]).then(([branchData,departmentData,policyData,summaryData])=>{
      setBranches(branchData)
      setDepartments(departmentData)
      setPolicy({...policyData,shift_start:policyData.shift_start||'',shift_end:policyData.shift_end||'',standard_daily_hours:policyData.standard_daily_hours??'',overtime_multiplier:policyData.overtime_multiplier??'',monthly_working_days:policyData.monthly_working_days??''})
      setSummary(summaryData)
    }).catch(err=>setError(err.message))
  },[companyId])

  const loadCandidateUnits=async(employeeKey:string,selectedCompanyId:string,force=false)=>{
    if(!selectedCompanyId||(!force&&candidateUnits[selectedCompanyId]))return
    try{
      const [branchData,departmentData]=await Promise.all([
        api(`/branches?company_id=${selectedCompanyId}`),
        api(`/departments?company_id=${selectedCompanyId}`)
      ])
      setCandidateUnits(current=>({...current,[selectedCompanyId]:{
        branches:branchData,departments:departmentData
      }}))
    }catch(err){
      setCandidateErrors(current=>({...current,[employeeKey]:err instanceof Error?err.message:'Could not load company branches and departments'}))
    }
  }
  const initializeCandidateForms=(importBatch:AttendanceImport)=>{
    const candidates=(importBatch.employees||[]).filter((employee:any)=>employee.classification==='new')
    const forms=Object.fromEntries(candidates.map((employee:any)=>[
      employee.employee_key,candidateFormValues(employee,String(importBatch.company_id))
    ]))
    setCandidateForms(forms)
    setCandidateUnits({})
    setCandidateErrors({})
    const companyCandidates=new Map<string,string>()
    candidates.forEach((employee:any)=>{
      const selectedCompanyId=forms[employee.employee_key].company_id
      if(selectedCompanyId&&!companyCandidates.has(selectedCompanyId)){
        companyCandidates.set(selectedCompanyId,employee.employee_key)
      }
    })
    companyCandidates.forEach((employeeKey,selectedCompanyId)=>{
      void loadCandidateUnits(employeeKey,selectedCompanyId,true)
    })
  }

  const chooseFile=async(nextFile:File|null)=>{
    setFile(nextFile)
    setBatch(null)
    setRowOriginalTimes({})
    setColumnInfo(null)
    setError('')
    setNotice('')
    if(!nextFile)return
    const data=new FormData()
    data.append('file',nextFile)
    try{
      const info=await api('/attendance/imports/columns',{method:'POST',body:data})
      setColumnInfo(info)
      setColumnMapping(info.mapping||{})
    }catch(err){setError(err instanceof Error?err.message:'Could not inspect this report')}
  }
  const upload=async()=>{
    if(!file||!companyId)return
    setBusy(true);setError('');setNotice('')
    const data=new FormData()
    data.append('file',file)
    data.append('company_id',companyId)
    const mapping=columnInfo?.special_layout?{}:{_header_row:columnInfo?.header_row,...Object.fromEntries(Object.entries(columnMapping).filter(([,value])=>value))}
    data.append('mapping',JSON.stringify(mapping))
    try{
      const result=await api('/attendance/imports',{method:'POST',body:data})
      setBatch(result)
      setRowOriginalTimes({})
      setNotice(result.duplicate_upload?'This report was already uploaded; the existing batch is shown.':'Report uploaded and staged for review.')
      await loadHistory()
    }catch(err){setError(err instanceof Error?err.message:'Could not upload attendance report')}
    finally{setBusy(false)}
  }
  const openBatch=async(batchId:string)=>{
    setError('');setNotice('')
    try{
      const loaded=await api(`/attendance/imports/${batchId}`)
      setBatch(loaded)
      setRowOriginalTimes({})
      initializeCandidateForms(loaded)
    }
    catch(err){setError(err instanceof Error?err.message:'Could not load import batch')}
  }
  const reparseBatch=async()=>{
    if(!batch)return
    if(!window.confirm('Refresh this unapproved batch from its stored report? Existing staged rows will be replaced.'))return
    setBusy(true);setError('');setNotice('')
    try{
      const updated=await api(`/attendance/imports/${batch.batch_id}/reparse`,{method:'POST'})
      setBatch(updated)
      setRowOriginalTimes({})
      initializeCandidateForms(updated)
      await loadHistory()
      setNotice('Report refreshed. Names and attendance punches were re-read from the stored workbook.')
    }catch(err){setError(err instanceof Error?err.message:'Could not refresh this report')}
    finally{setBusy(false)}
  }
  const updateCandidateField=(key:string,field:string,value:string)=>{
    setCandidateForms(current=>({...current,[key]:{...(current[key]||{}),[field]:value}}))
    setCandidateErrors(current=>({...current,[key]:''}))
  }
  const updateCandidateCompany=(key:string,value:string)=>{
    setCandidateForms(current=>({...current,[key]:{
      ...(current[key]||{}),company_id:value,branch_id:'',department_id:''
    }}))
    setCandidateErrors(current=>({...current,[key]:''}))
    void loadCandidateUnits(key,value)
  }
  const submitCandidateRegistration=(event:React.FormEvent<HTMLFormElement>,employee:any)=>{
    event.preventDefault()
    const form=candidateForms[employee.employee_key]||candidateFormValues(employee,String(batch?.company_id||companyId))
    const requiredFields:Array<[string,string]>=[
      ['employee_no','Payroll employee ID'],['company_id','Company'],['first_name','First name'],['last_name','Last name'],
      ['position','Position'],['employment_type','Employment type'],
      ['department_id','Department'],['branch_id','Branch'],['monthly_salary','Monthly salary']
    ]
    const missing=requiredFields
      .filter(([field])=>!String(form[field]||'').trim())
      .map(([,label])=>label)
    if(form.email&&!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email.trim()))missing.push('valid email')
    if(!Number.isFinite(Number(form.monthly_salary))||Number(form.monthly_salary)<=0){
      if(!missing.includes('Monthly salary'))missing.push('Monthly salary greater than zero')
    }
    if(missing.length){
      setCandidateErrors(current=>({...current,[employee.employee_key]:`Complete these fields: ${missing.join(', ')}.`}))
      return
    }
    setCandidateErrors(current=>({...current,[employee.employee_key]:''}))
    void decideEmployee(employee,'register')
  }
  const decideEmployee=async(employee:any,decision:'register'|'reject'|'pending')=>{
    setBusy(true);setError('')
    const form=candidateForms[employee.employee_key]||{}
    const registration={
      employee_no:form.employee_no||'',company_id:Number(form.company_id||batch?.company_id||companyId),
      branch_id:Number(form.branch_id||branches[0]?.id||0),
      department_id:Number(form.department_id||departments[0]?.id||0),
      first_name:form.first_name||'',last_name:form.last_name||'',
      email:form.email||'',position:form.position||'',
      employment_type:form.employment_type||'Regular',
      pay_frequency:form.pay_frequency||'Semi-monthly',
      attendance_tracked:form.attendance_tracked!=='false',
      monthly_salary:Number(form.monthly_salary||0)
    }
    try{
      const updated=await api(`/attendance/imports/${batch?.batch_id}/employees/decision`,{
        method:'PUT',body:JSON.stringify({employee_key:employee.employee_key,decision,registration:decision==='register'?registration:null})
      })
      setBatch(updated)
      setRowOriginalTimes({})
      setNotice(decision==='register'?'Registration queued; the employee is created only when the batch is approved.':decision==='reject'?'Employee ignored and recorded in the import history.':'Employee returned to review.')
    }catch(err){setError(err instanceof Error?err.message:'Could not save employee decision')}
    finally{setBusy(false)}
  }
  const updateRowDraft=(rowId:number,field:string,value:any)=>{
    if(!batch)return
    if(field==='time_in'||field==='time_out'){
      const originalRow=batch.rows?.find(item=>item.id===rowId)
      if(originalRow)setRowOriginalTimes(current=>current[rowId]?current:{
        ...current,[rowId]:{time_in:originalRow.time_in||null,time_out:originalRow.time_out||null}
      })
    }
    setBatch({...batch,rows:batch.rows?.map(row=>row.id===rowId?{...row,[field]:value}:row)})
  }
  const saveRow=async(row:any)=>{
    if(!batch)return
    setError('')
    const decision=row.row_decision==='duplicate'?'ignore':row.row_decision
    if(decision==='review'){
      setError('Choose Import, Replace existing, or Ignore before saving this row.')
      return
    }
    if(row.existing_attendance_id&&decision==='import'){
      setError('This row matches existing attendance. Choose Replace existing or Ignore.')
      return
    }
    const original=rowOriginalTimes[row.id]||{time_in:row.time_in||null,time_out:row.time_out||null}
    const changedTimes=(row.time_in||'').slice(0,5)!==(original.time_in||'').slice(0,5)||
      (row.time_out||'').slice(0,5)!==(original.time_out||'').slice(0,5)
    if((changedTimes||decision==='replace'||decision==='ignore')&&!row.correction_reason?.trim()){
      setError('Enter a reason for changing times, replacing, or ignoring this row.')
      return
    }
    setBusy(true)
    try{
      const updated=await api(`/attendance/imports/${batch.batch_id}/rows/${row.id}`,{
        method:'PUT',body:JSON.stringify({
          time_in:row.time_in||null,time_out:row.time_out||null,
          decision,reason:row.correction_reason||'',
          overtime_approved:!!row.overtime_approved
        })
      })
      setBatch(updated)
      const savedRow=updated.rows?.find((item:any)=>item.id===row.id)
      setRowOriginalTimes(current=>({...current,[row.id]:{
        time_in:savedRow?.time_in||null,time_out:savedRow?.time_out||null
      }}))
      setNotice('Attendance review saved with an audit entry.')
    }catch(err){setError(err instanceof Error?err.message:'Could not save attendance review')}
    finally{setBusy(false)}
  }
  const approveBatch=async()=>{
    if(!batch)return
    setBusy(true);setError('')
    try{
      const updated=await api(`/attendance/imports/${batch.batch_id}/approve`,{method:'POST'})
      setBatch(updated);setRowOriginalTimes({})
      const refreshed=updated.payroll_periods_updated?.length||0
      setNotice(refreshed
        ? `Attendance approved. Payroll was automatically refreshed for ${refreshed} prepared period${refreshed===1?'':'s'}.`
        : 'Attendance approved. Matching draft payroll periods will include it when processed; finalized periods stay locked.')
      await Promise.all([loadHistory(),api(`/attendance/summary?company_id=${companyId}`).then(setSummary)])
    }catch(err){setError(err instanceof Error?err.message:'Could not approve this import')}
    finally{setBusy(false)}
  }
  const savePolicy=async(e:React.FormEvent)=>{
    e.preventDefault();setBusy(true);setError('')
    const payload={
      shift_start:policy.shift_start||null,shift_end:policy.shift_end||null,
      break_minutes:Number(policy.break_minutes||0),grace_minutes:Number(policy.grace_minutes||0),
      workdays:policy.workdays||[],
      standard_daily_hours:policy.standard_daily_hours===''?null:Number(policy.standard_daily_hours),
      overtime_multiplier:policy.overtime_multiplier===''?null:Number(policy.overtime_multiplier),
      monthly_working_days:policy.monthly_working_days===''?null:Number(policy.monthly_working_days)
    }
    try{
      const saved=await api(`/attendance/policies/${companyId}`,{method:'PUT',body:JSON.stringify(payload)})
      setPolicy({...saved,shift_start:saved.shift_start||'',shift_end:saved.shift_end||'',standard_daily_hours:saved.standard_daily_hours??'',overtime_multiplier:saved.overtime_multiplier??'',monthly_working_days:saved.monthly_working_days??''})
      setNotice('Attendance policy saved. Future imports will use these configured rules.')
      const refresh=[api(`/attendance/summary?company_id=${companyId}`)]
      if(batch?.status==='Review')refresh.push(api(`/attendance/imports/${batch.batch_id}`))
      const result=await Promise.all(refresh)
      setSummary(result[0])
      if(result[1]){setBatch(result[1]);setRowOriginalTimes({})}
    }catch(err){setError(err instanceof Error?err.message:'Could not save attendance policy')}
    finally{setBusy(false)}
  }

  const statusOptions=Array.from(new Set((batch?.rows||[]).map(row=>row.status))).sort()
  const visibleRows=(batch?.rows||[]).filter(row=>
    (!statusFilter||row.status===statusFilter)&&
    (!employeeFilter||`${row.employee_name} ${row.biometric_id||''}`.toLowerCase().includes(employeeFilter.toLowerCase()))&&
    (!startFilter||row.work_date>=startFilter)&&(!endFilter||row.work_date<=endFilter)
  )
  const newEmployees=batch?.status==='Review'?(batch?.employees||[]).filter(employee=>employee.classification==='new'):[]
  const companyMismatches=batch?.status==='Review'?(batch?.employees||[]).filter(employee=>employee.classification==='company_mismatch'):[]
  const canReparseBatch=!!batch?.employees?.every((employee:any)=>
    ['pending','matched'].includes(employee.decision)&&!employee.registration
  )&&!!batch?.rows?.every((row:any)=>
    !row.correction_reason&&!row.overtime_approved&&!['replace','ignore'].includes(row.row_decision)
  )
  const metrics=[
    ['Attendance records',summary?.total_records??0],
    ['Late records',summary?.late??0],
    ['Incomplete',summary?.incomplete??0],
    ['For review',summary?.for_review??0],
    ['Overtime candidates',summary?.overtime??0]
  ]
  const mappingFields=[
    ['employee_id','Employee / biometric ID'],
    ['employee_name','Employee name'],
    ['date','Attendance date'],
    ['time_in','Time in'],
    ['time_out','Time out'],
    ['timestamp','Punch timestamp'],
    ['direction','Punch direction']
  ]

  return <>
    <PageHeader title="Biometric attendance" subtitle="Import, review, correct, and approve attendance from biometric exports."/>
    <div className="stats-grid attendance-stats">{metrics.map(([label,value])=><div className="stat-card" key={label}><span>{label}</span><strong>{value}</strong><small>Approved database records</small></div>)}</div>
    {error&&<div className="attendance-alert error"><AlertTriangle size={17}/>{error}</div>}
    {notice&&<div className="attendance-alert success"><CheckCircle2 size={17}/>{notice}</div>}

    <section className="panel attendance-policy">
      <div className="panel-head"><div><h2>Attendance rules</h2><p>Configure schedules before calculating punctuality or overtime.</p></div><span className={`status ${policy.configured?'active':'review'}`}>{policy.configured?'Configured':'Not configured'}</span></div>
      <form className="policy-form" onSubmit={savePolicy}>
        <label>Company<select value={companyId} onChange={e=>setCompanyId(e.target.value)}>{companies.map(company=><option key={company.id} value={company.id}>{company.name}</option>)}</select></label>
        <label>Shift start<input type="time" value={policy.shift_start||''} onChange={e=>setPolicy({...policy,shift_start:e.target.value})}/></label>
        <label>Shift end<input type="time" value={policy.shift_end||''} onChange={e=>setPolicy({...policy,shift_end:e.target.value})}/></label>
        <label>Break (minutes)<input type="number" min="0" value={policy.break_minutes??0} onChange={e=>setPolicy({...policy,break_minutes:e.target.value})}/></label>
        <label>Grace period (minutes)<input type="number" min="0" value={policy.grace_minutes??0} onChange={e=>setPolicy({...policy,grace_minutes:e.target.value})}/></label>
        <label>Standard daily hours<input type="number" min="0.1" step="0.1" value={policy.standard_daily_hours} onChange={e=>setPolicy({...policy,standard_daily_hours:e.target.value})}/></label>
        <label>Monthly working days<input type="number" min="1" max="31" step="0.5" value={policy.monthly_working_days} onChange={e=>setPolicy({...policy,monthly_working_days:e.target.value})}/></label>
        <label>Overtime multiplier<input type="number" min="0.1" step="0.1" value={policy.overtime_multiplier} onChange={e=>setPolicy({...policy,overtime_multiplier:e.target.value})}/></label>
        <div className="workdays"><span>Scheduled workdays</span><div>{['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].map((day,index)=><label key={day}><input type="checkbox" checked={(policy.workdays||[]).includes(index)} onChange={e=>setPolicy({...policy,workdays:e.target.checked?[...(policy.workdays||[]),index]:(policy.workdays||[]).filter((value:number)=>value!==index)})}/>{day}</label>)}</div></div>
        <button className="outline-btn" disabled={busy}><Save size={15}/> Save attendance rules</button>
      </form>
      {!policy.configured&&<p className="policy-warning"><AlertTriangle size={15}/> Without a configured shift the system will not infer lateness, undertime, overtime, or absence.</p>}
    </section>

    <div className="attendance-grid">
      <section className="panel upload-panel">
        <div className="panel-head"><div><h2>Import report</h2><p>CSV, Excel 97-2003 (.xls), or Excel workbook (.xlsx), up to 15 MB.</p></div><Upload size={19}/></div>
        <div className="upload-controls">
          <label>Company<select value={companyId} onChange={e=>setCompanyId(e.target.value)}>{companies.map(company=><option key={company.id} value={company.id}>{company.name}</option>)}</select></label>
          <label>Biometric export<input type="file" accept=".csv,.xls,.xlsx" onChange={e=>chooseFile(e.target.files?.[0]||null)}/></label>
          {columnInfo&&<div className="mapping-preview">
            <strong>{columnInfo.sheet_name}</strong>
            {columnInfo.special_layout?<p>Detected the supported StandardReport daily-punch layout. A single punch will be flagged incomplete rather than treated as both in and out.</p>:<>
              <p>Confirm or adjust columns before staging the import.</p>
              <div className="mapping-grid">{mappingFields.map(([field,label])=><label key={field}>{label}<select value={columnMapping[field]||''} onChange={e=>setColumnMapping({...columnMapping,[field]:e.target.value})}><option value="">Not mapped</option>{columnInfo.headers.map((header:string,index:number)=><option key={`${index}-${header}`} value={header}>{header||`Column ${index+1}`}</option>)}</select></label>)}</div>
            </>}
          </div>}
          <button className="primary-btn" disabled={!file||busy||!columnInfo} onClick={upload}><Upload size={16}/>{busy?'Working...':'Upload and preview'}</button>
        </div>
      </section>

      <section className="panel history-panel">
        <div className="panel-head"><div><h2><History size={17}/> Import history</h2><p>Saved batches and approval outcomes</p></div></div>
        <div className="history-list">{history.length?history.map(item=><button key={item.batch_id} className={batch?.batch_id===item.batch_id?'selected':''} onClick={()=>openBatch(item.batch_id)}>
          <strong>{item.original_filename}</strong><span>{item.company_name} · {item.date_start||'Date range pending'} to {item.date_end||'—'}</span><small>{item.status} · {item.total_records} records · {item.created_at}</small>
        </button>):<p className="empty-note">No biometric imports yet.</p>}</div>
      </section>
    </div>

    {batch&&<section className="panel batch-panel">
      <div className="panel-head batch-heading"><div><h2>{batch.original_filename}</h2><p>Batch {batch.batch_id} · {batch.date_start} to {batch.date_end} · {batch.sheet_name||'Attendance report'}</p></div><div className="batch-actions"><span className={`status ${batch.status==='Approved'?'active':'review'}`}>{batch.status}</span>{batch.status==='Review'&&<>{canReparseBatch&&<button className="outline-btn" disabled={busy} onClick={reparseBatch}><History size={15}/> Refresh parsed report</button>}<button className="primary-btn" disabled={busy} onClick={approveBatch}><CheckCircle2 size={16}/> Approve attendance and import</button></>}</div></div>
      <div className="batch-summary"><span><strong>{batch.total_records}</strong> records</span><span><strong>{batch.matched_count}</strong> existing matched</span><span><strong>{batch.new_count}</strong> new detected</span><span><strong>{batch.imported_count}</strong> imported</span><span><strong>{batch.duplicate_count}</strong> duplicate</span><span><strong>{batch.review_count}</strong> for review</span></div>
      {newEmployees.length>0&&<div className="new-employees">
        <h3>Newly detected employees</h3>
        <p>Complete the required employee details to queue registration, or ignore the candidate. The employee is created only when the attendance batch is approved.</p>
        {newEmployees.map(employee=>{
          const form=candidateForms[employee.employee_key]||candidateFormValues(employee,String(batch.company_id))
          const options=candidateUnits[form.company_id]||null
          return <div className="new-employee-card" key={employee.employee_key}>
            <div className="candidate-heading"><div><strong>{employee.employee_name}</strong><small>Biometric ID: {employee.biometric_id||'Missing'} · {batch.rows?.filter(row=>row.employee_key===employee.employee_key).length||0} attendance records</small></div><span className={`status ${employee.decision==='register'?'active':employee.decision==='reject'?'rejected':'review'}`}>{employee.decision==='pending'?'Needs decision':employee.decision==='reject'?'Ignored':'Registration pending'}</span></div>
              {employee.decision!=='reject'&&<form className="registration-grid" noValidate onSubmit={e=>submitCandidateRegistration(e,employee)}>
              <label>Payroll employee ID<input required value={form.employee_no||''} onChange={e=>updateCandidateField(employee.employee_key,'employee_no',e.target.value)}/></label>
              <label>First name<input required value={form.first_name||''} onChange={e=>updateCandidateField(employee.employee_key,'first_name',e.target.value)}/></label>
              <label>Last name<input required value={form.last_name||''} onChange={e=>updateCandidateField(employee.employee_key,'last_name',e.target.value)}/></label>
              <label>Email (optional)<input type="email" value={form.email||''} onChange={e=>updateCandidateField(employee.employee_key,'email',e.target.value)}/></label>
              <label>Position<input required value={form.position||''} onChange={e=>updateCandidateField(employee.employee_key,'position',e.target.value)}/></label>
              <label>Employment type<input required value={form.employment_type||'Regular'} onChange={e=>updateCandidateField(employee.employee_key,'employment_type',e.target.value)}/></label>
              <label>Pay frequency<select value={form.pay_frequency||'Semi-monthly'} onChange={e=>updateCandidateField(employee.employee_key,'pay_frequency',e.target.value)}><option value="Weekly">Weekly</option><option value="Semi-monthly">Every 15 days</option></select></label>
              <label>Attendance tracking<select value={form.attendance_tracked||'true'} onChange={e=>updateCandidateField(employee.employee_key,'attendance_tracked',e.target.value)}><option value="true">Biometric</option><option value="false">Not tracked</option></select></label>
              <label>Company<select required value={form.company_id||''} onChange={e=>updateCandidateCompany(employee.employee_key,e.target.value)}><option value="">Select company</option>{companies.map(company=><option key={company.id} value={company.id}>{company.name}</option>)}</select></label>
              <label>Department<select required disabled={!options} value={form.department_id||''} onChange={e=>updateCandidateField(employee.employee_key,'department_id',e.target.value)}><option value="">{options?'Select department':'Loading departments...'}</option>{options?.departments.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
              <label>Branch<select required disabled={!options} value={form.branch_id||''} onChange={e=>updateCandidateField(employee.employee_key,'branch_id',e.target.value)}><option value="">{options?'Select branch':'Loading branches...'}</option>{options?.branches.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
              <label>Monthly salary<input required type="number" min="0.01" step="0.01" value={form.monthly_salary||''} onChange={e=>updateCandidateField(employee.employee_key,'monthly_salary',e.target.value)}/></label>
              {candidateErrors[employee.employee_key]&&<div className="attendance-alert error" role="alert">{candidateErrors[employee.employee_key]}</div>}
              <div className="candidate-actions"><button className="outline-btn" type="submit" disabled={busy}><Save size={15}/> Queue registration</button><button type="button" className="text-danger" disabled={busy} onClick={()=>decideEmployee(employee,'reject')}><XCircle size={15}/> Delete / ignore</button></div>
            </form>}
            {employee.decision==='reject'&&<button className="outline-btn" disabled={busy} onClick={()=>decideEmployee(employee,'pending')}>Undo ignore</button>}
          </div>
        })}
      </div>}
      {companyMismatches.length>0&&<div className="attendance-alert error"><AlertTriangle size={17}/>{companyMismatches.length} biometric ID(s) belong to another company. This batch cannot be approved; choose the correct company and upload the report again.</div>}

      <div className="review-toolbar">
        <label>Employee<input placeholder="Search name or ID" value={employeeFilter} onChange={e=>setEmployeeFilter(e.target.value)}/></label>
        <label>Status<select value={statusFilter} onChange={e=>setStatusFilter(e.target.value)}><option value="">All statuses</option>{statusOptions.map(status=><option key={status}>{status}</option>)}</select></label>
        <label>From<input type="date" value={startFilter} onChange={e=>setStartFilter(e.target.value)}/></label>
        <label>To<input type="date" value={endFilter} onChange={e=>setEndFilter(e.target.value)}/></label>
      </div>
      <div className="table-card attendance-table"><table><thead><tr><th>Employee ID / Name</th><th>Date</th><th>Time in</th><th>Time out</th><th>Hours</th><th>Late</th><th>Undertime</th><th>Overtime</th><th>Status / action</th></tr></thead><tbody>
        {visibleRows.map(row=><tr key={row.id}>
          <td><strong>{row.employee_name}</strong><span className="subtext">{row.biometric_id||'No biometric ID'}{row.department_name?` · ${row.department_name}`:''}</span></td>
          <td>{row.work_date}</td>
          <td><input aria-label="Time in" type="time" disabled={batch.status!=='Review'} value={row.time_in?.slice(0,5)||''} onChange={e=>updateRowDraft(row.id,'time_in',e.target.value)}/></td>
          <td><input aria-label="Time out" type="time" disabled={batch.status!=='Review'} value={row.time_out?.slice(0,5)||''} onChange={e=>updateRowDraft(row.id,'time_out',e.target.value)}/></td>
          <td>{row.hours_worked??'—'}</td>
          <td>{row.minutes_late||0} min</td>
          <td>{row.minutes_undertime||0} min</td>
          <td>{row.overtime_minutes||0} min{row.overtime_minutes>0&&<label className="overtime-approval"><input type="checkbox" disabled={batch.status!=='Review'} checked={!!row.overtime_approved} onChange={e=>updateRowDraft(row.id,'overtime_approved',e.target.checked)}/> Approve OT</label>}</td>
          <td><span className={`status ${row.status==='Present'?'active':'review'}`}>{row.status}</span><select disabled={batch.status!=='Review'} value={row.row_decision==='duplicate'?'ignore':row.row_decision} onChange={e=>updateRowDraft(row.id,'row_decision',e.target.value)}><option value="import" disabled={!!row.existing_attendance_id}>Import</option>{row.existing_attendance_id&&<option value="replace">Replace existing</option>}<option value="ignore">Ignore</option>{row.row_decision==='review'&&<option value="review">Choose action</option>}</select><input className="reason-input" disabled={batch.status!=='Review'} placeholder="Reason if correcting/ignoring" value={row.correction_reason||''} onChange={e=>updateRowDraft(row.id,'correction_reason',e.target.value)}/><button className="outline-btn save-row" disabled={busy||batch.status!=='Review'} onClick={()=>saveRow(row)}><Save size={13}/> Save</button>{row.review_flags?.length>0&&<small className="flags">{row.review_flags.join(', ')}</small>}</td>
        </tr>)}
      </tbody></table>{visibleRows.length===0&&<p className="empty-note">No attendance rows match these filters.</p>}</div>
    </section>}
  </>
}

function Placeholder({title,subtitle}:{title:string;subtitle:string}) {
  return <>
    <PageHeader title={title} subtitle={subtitle} action={<button className="primary-btn"><Plus size={17}/> New record</button>}/>
    <div className="placeholder-panel"><div className="placeholder-icon"><ReceiptText size={28}/></div><h2>{title} workspace</h2><p>This module is connected to the payroll platform and ready for data entry.</p><button className="outline-btn">Create first record</button></div>
  </>
}
