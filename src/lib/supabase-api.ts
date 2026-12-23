import { requireSupabase } from './supabase'

type ApiOptions = Pick<RequestInit, 'method' | 'body'>
type JsonRecord = Record<string, any>

function parseBody(options?: ApiOptions): JsonRecord {
  if (typeof options?.body !== 'string') {
    throw new Error('A JSON request body is required.')
  }
  try {
    return JSON.parse(options.body) as JsonRecord
  } catch {
    throw new Error('The request body is not valid JSON.')
  }
}

function throwDatabaseError(error: { code?: string; message: string }): never {
  if (error.code === '23505') {
    if (error.message.includes('companies_code_key')) {
      throw new Error('Company code already exists.')
    }
    if (error.message.includes('employees_employee_no_key')) {
      throw new Error('Employee number already exists.')
    }
    if (error.message.includes('employees_company_biometric_id_unique')) {
      throw new Error('Biometric ID is already assigned within this company.')
    }
    throw new Error('A record with the same unique value already exists.')
  }
  if (error.code === '23503') {
    throw new Error('Cannot delete this record while linked records exist.')
  }
  throw new Error(error.message)
}

function check<T extends { error: { code?: string; message: string } | null }>(result: T): T {
  if (result.error) throwDatabaseError(result.error)
  return result
}

async function writeAudit(
  client: ReturnType<typeof requireSupabase>,
  companyId: number | null,
  action: string,
  affectedRecord: string,
  oldValue: JsonRecord | null,
  newValue: JsonRecord | null
) {
  const { data, error: userError } = await client.auth.getUser()
  if (userError) throw new Error(`Could not identify the signed-in administrator: ${userError.message}`)
  if (!data.user) throw new Error('Administrator sign-in is required.')
  const { error } = await client.from('audit_logs').insert({
    user_id: data.user.id,
    company_id: companyId,
    action,
    affected_record: affectedRecord,
    old_value: oldValue,
    new_value: newValue
  })
  if (error) throwDatabaseError(error)
}

async function getCompanyRows(client: ReturnType<typeof requireSupabase>) {
  const [companiesResult, branchesResult, employeesResult] = await Promise.all([
    client.from('companies').select('*'),
    client.from('branches').select('company_id'),
    client.from('employees').select('company_id')
  ])
  check(companiesResult)
  check(branchesResult)
  check(employeesResult)
  return (companiesResult.data || []).map((company: JsonRecord) => ({
    ...company,
    branches: (branchesResult.data || []).filter((row: JsonRecord) => row.company_id === company.id).length,
    employees: (employeesResult.data || []).filter((row: JsonRecord) => row.company_id === company.id).length
  }))
}

async function getEmployeeRows(client: ReturnType<typeof requireSupabase>, url: URL) {
  let query = client.from('employees')
    .select('*,company:companies(name),branch:branches(name),department:departments(name)')
    .order('last_name')
    .order('first_name')
  const companyId = url.searchParams.get('company_id')
  const status = url.searchParams.get('status')
  if (companyId) query = query.eq('company_id', Number(companyId))
  if (status) query = query.eq('status', status)
  const { data, error } = await query
  if (error) throwDatabaseError(error)
  return (data || []).map((employee: JsonRecord) => ({
    ...employee,
    company_name: employee.company?.name ?? '',
    branch_name: employee.branch?.name ?? null,
    department_name: employee.department?.name ?? ''
  }))
}

async function validateEmployeeAssignments(
  client: ReturnType<typeof requireSupabase>,
  payload: JsonRecord
) {
  const { data: company, error: companyError } = await client
    .from('companies').select('id').eq('id', payload.company_id).maybeSingle()
  if (companyError) throwDatabaseError(companyError)
  if (!company) throw new Error('Choose a valid company.')

  const { data: branch, error: branchError } = await client
    .from('branches').select('id').eq('id', payload.branch_id).eq('company_id', payload.company_id).maybeSingle()
  if (branchError) throwDatabaseError(branchError)
  if (!branch) throw new Error('Choose a branch belonging to the selected company.')

  const { data: department, error: departmentError } = await client
    .from('departments').select('id').eq('id', payload.department_id).eq('company_id', payload.company_id).maybeSingle()
  if (departmentError) throwDatabaseError(departmentError)
  if (!department) throw new Error('Choose a department belonging to the selected company.')
}

async function createOrganizationUnit(
  client: ReturnType<typeof requireSupabase>,
  table: 'branches' | 'departments',
  body: JsonRecord
) {
  const name = String(body.name || '').trim()
  if (!name) throw new Error(`${table === 'branches' ? 'Branch' : 'Department'} name cannot be blank.`)
  const { data: company, error: companyError } = await client
    .from('companies').select('id').eq('id', body.company_id).maybeSingle()
  if (companyError) throwDatabaseError(companyError)
  if (!company) throw new Error('Company not found.')
  const { data: existing, error: existingError } = await client
    .from(table).select('id,name').eq('company_id', body.company_id)
  if (existingError) throwDatabaseError(existingError)
  if ((existing || []).some((row: JsonRecord) => row.name.trim().toLowerCase() === name.toLowerCase())) {
    throw new Error(`That ${table === 'branches' ? 'branch' : 'department'} already exists for this company.`)
  }
  const inserted = table === 'branches'
    ? await client.from('branches')
      .insert({ company_id: body.company_id, name, address: String(body.address || '').trim() })
      .select('id,name').single()
    : await client.from('departments')
      .insert({ company_id: body.company_id, name })
      .select('id,name').single()
  const { data, error } = inserted
  if (error) throwDatabaseError(error)
  await writeAudit(
    client,
    body.company_id,
    `Added ${table === 'branches' ? 'branch' : 'department'}`,
    `${table === 'branches' ? 'branch' : 'department'}:${data.id}`,
    null,
    { name }
  )
  return { id: data.id, name: data.name }
}

async function deleteCompany(client: ReturnType<typeof requireSupabase>, companyId: number) {
  const { data: company, error: companyError } = await client
    .from('companies').select('*').eq('id', companyId).maybeSingle()
  if (companyError) throwDatabaseError(companyError)
  if (!company) throw new Error('Company not found.')

  const dependencies: [string, string, string][] = [
    ['employees', 'employee', 'employees'],
    ['branches', 'branch', 'branches'],
    ['departments', 'department', 'departments'],
    ['payroll_periods', 'payroll period', 'payroll periods'],
    ['payroll_runs', 'payroll record', 'payroll records'],
    ['attendance_policies', 'attendance policy', 'attendance policies'],
    ['biometric_imports', 'attendance import', 'attendance imports'],
    ['user_profiles', 'user account', 'user accounts'],
    ['audit_logs', 'audit record', 'audit records']
  ]
  const counts = await Promise.all(dependencies.map(async ([table]) => {
    const { count, error } = await client.from(table).select('id', { count: 'exact', head: true })
      .eq('company_id', companyId)
    if (error) throwDatabaseError(error)
    return count || 0
  }))
  const linked = dependencies.flatMap(([table, singular, plural], index) =>
    counts[index] ? [`${counts[index]} ${counts[index] === 1 ? singular : plural}`] : []
  )
  if (linked.length) {
    throw new Error(`Cannot delete this company while it has linked records: ${linked.join(', ')}.`)
  }
  const { error } = await client.from('companies').delete().eq('id', companyId)
  if (error) throwDatabaseError(error)
  await writeAudit(
    client,
    null,
    'Deleted company',
    `company:${companyId}`,
    { id: companyId, name: company.name, code: company.code },
    { deleted: true }
  )
  return { id: companyId, deleted: true }
}

async function deleteEmployee(client: ReturnType<typeof requireSupabase>, employeeId: number) {
  const { data: employee, error: employeeError } = await client
    .from('employees').select('id,employee_no,company_id').eq('id', employeeId).maybeSingle()
  if (employeeError) throwDatabaseError(employeeError)
  if (!employee) throw new Error('Employee not found.')

  const dependencies: [string, string, string, string][] = [
    ['attendance', 'id', 'attendance record', 'attendance records'],
    ['payroll_runs', 'id', 'payroll record', 'payroll records'],
    ['loans', 'id', 'loan or advance', 'loans or advances'],
    ['leaves', 'id', 'leave record', 'leave records'],
    ['attendance_import_employees', 'employee_key', 'attendance import', 'attendance imports']
  ]
  const counts = await Promise.all(dependencies.map(async ([table, column]) => {
    const { count, error } = await client.from(table).select(column, { count: 'exact', head: true })
      .eq('employee_id', employeeId)
    if (error) throwDatabaseError(error)
    return count || 0
  }))
  const linked = dependencies.flatMap(([, , singular, plural], index) =>
    counts[index] ? [`${counts[index]} ${counts[index] === 1 ? singular : plural}`] : []
  )
  if (linked.length) {
    throw new Error(`Cannot remove this employee while linked records exist: ${linked.join(', ')}. Deactivate the employee instead.`)
  }
  const { error } = await client.from('employees').delete().eq('id', employeeId)
  if (error) throwDatabaseError(error)
  await writeAudit(
    client,
    employee.company_id,
    'Removed employee',
    `employee:${employeeId}`,
    { id: employeeId, employee_no: employee.employee_no },
    { removed: true }
  )
  return { id: employeeId, deleted: true }
}

async function getAttendanceSummary(
  client: ReturnType<typeof requireSupabase>,
  url: URL
) {
  const records: JsonRecord[] = []
  for (let offset = 0; ; offset += 1000) {
    let query = client.from('attendance')
      .select('status,minutes_late,minutes_undertime,overtime_minutes,employee:employees!inner(company_id)')
      .order('id')
      .range(offset, offset + 999)
    const companyId = url.searchParams.get('company_id')
    const startDate = url.searchParams.get('start_date')
    const endDate = url.searchParams.get('end_date')
    if (companyId) query = query.eq('employee.company_id', Number(companyId))
    if (startDate) query = query.gte('work_date', startDate)
    if (endDate) query = query.lte('work_date', endDate)
    const { data, error } = await query
    if (error) throwDatabaseError(error)
    const page = data || []
    records.push(...page)
    if (page.length < 1000) break
  }
  const present = records.filter(record =>
    ['Present', 'Late', 'Undertime', 'Overtime'].includes(record.status) ||
    String(record.status).includes(' / ')
  )
  const late = records.filter(record => Number(record.minutes_late || 0) > 0)
  const overtime = records.filter(record => Number(record.overtime_minutes || 0) > 0)
  return {
    total_records: records.length,
    present: present.length,
    incomplete: records.filter(record => record.status === 'Incomplete').length,
    for_review: records.filter(record => record.status === 'For Review').length,
    late: late.length,
    overtime: overtime.length,
    late_minutes: records.reduce((sum, record) => sum + Number(record.minutes_late || 0), 0),
    undertime_minutes: records.reduce((sum, record) => sum + Number(record.minutes_undertime || 0), 0),
    overtime_minutes: records.reduce((sum, record) => sum + Number(record.overtime_minutes || 0), 0)
  }
}

async function getAttendancePolicy(
  client: ReturnType<typeof requireSupabase>,
  companyId: number
) {
  const { data, error } = await client.from('attendance_policies')
    .select('*').eq('company_id', companyId).maybeSingle()
  if (error) throwDatabaseError(error)
  if (!data) {
    return {
      company_id: companyId,
      shift_start: null,
      shift_end: null,
      break_minutes: 0,
      grace_minutes: 0,
      workdays: [],
      standard_daily_hours: null,
      overtime_multiplier: null,
      monthly_working_days: null,
      configured: false
    }
  }
  const shiftStart = data.shift_start ? String(data.shift_start).slice(0, 5) : null
  const shiftEnd = data.shift_end ? String(data.shift_end).slice(0, 5) : null
  return {
    ...data,
    shift_start: shiftStart,
    shift_end: shiftEnd,
    workdays: data.workdays || [],
    configured: Boolean(shiftStart && shiftEnd)
  }
}

async function listAttendanceImports(client: ReturnType<typeof requireSupabase>) {
  const { data, error } = await client.from('biometric_imports')
    .select('id,batch_id,company_id,original_filename,date_start,date_end,status,total_records,matched_count,new_count,imported_count,duplicate_count,rejected_count,review_count,created_at,approved_at,uploaded_by')
    .order('id', { ascending: false })
  if (error) throwDatabaseError(error)
  const imports = data || []
  const companyIds = [...new Set(imports.map((item: JsonRecord) => item.company_id))]
  const userIds = [...new Set(imports.map((item: JsonRecord) => item.uploaded_by))]
  const [companiesResult, profilesResult] = await Promise.all([
    companyIds.length
      ? client.from('companies').select('id,name').in('id', companyIds)
      : Promise.resolve({ data: [], error: null }),
    userIds.length
      ? client.from('user_profiles').select('id,name').in('id', userIds)
      : Promise.resolve({ data: [], error: null })
  ])
  if (companiesResult.error) throwDatabaseError(companiesResult.error)
  if (profilesResult.error) throwDatabaseError(profilesResult.error)
  const companies = new Map((companiesResult.data || []).map((company: JsonRecord) => [company.id, company.name]))
  const profiles = new Map((profilesResult.data || []).map((profile: JsonRecord) => [profile.id, profile.name]))
  return imports.map((item: JsonRecord) => ({
    ...item,
    company_name: companies.get(item.company_id) || '',
    uploaded_by_name: profiles.get(item.uploaded_by) || ''
  }))
}

async function getAttendanceImport(
  client: ReturnType<typeof requireSupabase>,
  batchId: string
) {
  const { data: batch, error: batchError } = await client.from('biometric_imports')
    .select('*').eq('batch_id', batchId).maybeSingle()
  if (batchError) throwDatabaseError(batchError)
  if (!batch) throw new Error('Import batch not found.')
  const [employeesResult, rowsResult, companyResult] = await Promise.all([
    client.from('attendance_import_employees').select('*')
      .eq('import_id', batch.id).order('employee_name'),
    client.from('attendance_import_rows').select('*')
      .eq('import_id', batch.id).order('work_date'),
    client.from('companies').select('name').eq('id', batch.company_id).maybeSingle()
  ])
  if (employeesResult.error) throwDatabaseError(employeesResult.error)
  if (rowsResult.error) throwDatabaseError(rowsResult.error)
  if (companyResult.error) throwDatabaseError(companyResult.error)
  const candidates = employeesResult.data || []
  const employeeIds = [...new Set(candidates.map((item: JsonRecord) => item.employee_id).filter(Boolean))]
  const employeeResult = employeeIds.length
    ? await client.from('employees').select('id,attendance_tracked,department_id').in('id', employeeIds)
    : { data: [], error: null }
  if (employeeResult.error) throwDatabaseError(employeeResult.error)
  const departmentIds = [...new Set((employeeResult.data || []).map((item: JsonRecord) => item.department_id).filter(Boolean))]
  const departmentResult = departmentIds.length
    ? await client.from('departments').select('id,name').in('id', departmentIds)
    : { data: [], error: null }
  if (departmentResult.error) throwDatabaseError(departmentResult.error)
  const candidatesByKey = new Map(candidates.map((item: JsonRecord) => [item.employee_key, item]))
  const employeesById = new Map((employeeResult.data || []).map((item: JsonRecord) => [item.id, item]))
  const departmentsById = new Map((departmentResult.data || []).map((item: JsonRecord) => [item.id, item.name]))
  const rows = (rowsResult.data || []).map((row: JsonRecord) => {
    const candidate = candidatesByKey.get(row.employee_key) as JsonRecord | undefined
    const employee = candidate?.employee_id ? employeesById.get(candidate.employee_id) as JsonRecord | undefined : undefined
    return {
      ...row,
      review_flags: row.review_flags || [],
      employee_name: candidate?.employee_name || '',
      biometric_id: candidate?.biometric_id || null,
      classification: candidate?.classification || '',
      decision: candidate?.decision || '',
      employee_id: candidate?.employee_id || null,
      employee_attendance_tracked: employee?.attendance_tracked ?? null,
      department_name: employee?.department_id ? departmentsById.get(employee.department_id) || null : null
    }
  })
  const { storage_path, source_sha256, ...publicBatch } = batch
  return {
    ...publicBatch,
    company_name: companyResult.data?.name || '',
    column_mapping: batch.column_mapping || {},
    employees: candidates,
    rows,
    duplicate_upload: false
  }
}

export async function supabaseApi(path: string, options?: ApiOptions) {
  const client = requireSupabase()
  const url = new URL(path, window.location.origin)
  const segments = url.pathname.split('/').filter(Boolean)
  const method = (options?.method || 'GET').toUpperCase()
  const [resource, id, action] = segments

  if (resource === 'companies' && segments.length === 1) {
    if (method === 'GET') return getCompanyRows(client)
    const body = parseBody(options)
    if (method === 'POST') {
      const { data, error } = await client.from('companies')
        .insert(body).select('id').single()
      if (error) throwDatabaseError(error)
      return { id: data.id }
    }
    throw new Error(`Unsupported companies method: ${method}`)
  }

  if (resource === 'companies' && id) {
    const companyId = Number(id)
    if (!Number.isInteger(companyId) || companyId <= 0) throw new Error('Invalid company ID.')
    if (method === 'DELETE') return deleteCompany(client, companyId)
    if (method === 'PUT') {
      const body = parseBody(options)
      const { data: previous, error: lookupError } = await client
        .from('companies').select('*').eq('id', companyId).maybeSingle()
      if (lookupError) throwDatabaseError(lookupError)
      if (!previous) throw new Error('Company not found.')
      const { error } = await client.from('companies').update(body).eq('id', companyId)
      if (error) throwDatabaseError(error)
      await writeAudit(client, companyId, 'Updated company', `company:${companyId}`, previous, body)
      return { id: companyId }
    }
  }

  if (resource === 'employees' && segments.length === 1 && method === 'GET') {
    return getEmployeeRows(client, url)
  }

  if (resource === 'employees' && segments.length === 1 && method === 'POST') {
    const body = parseBody(options)
    await validateEmployeeAssignments(client, body)
    const { data, error } = await client.from('employees')
      .insert({ ...body, status: 'Active' }).select('id').single()
    if (error) throwDatabaseError(error)
    return { id: data.id }
  }

  if (resource === 'employees' && id) {
    const employeeId = Number(id)
    if (!Number.isInteger(employeeId) || employeeId <= 0) throw new Error('Invalid employee ID.')
    if (action === 'status' && method === 'PUT') {
      const body = parseBody(options)
      if (!['Active', 'Inactive'].includes(body.status)) {
        throw new Error('Employee status must be Active or Inactive.')
      }
      const { data: employee, error: lookupError } = await client
        .from('employees').select('company_id,status').eq('id', employeeId).maybeSingle()
      if (lookupError) throwDatabaseError(lookupError)
      if (!employee) throw new Error('Employee not found.')
      const { error } = await client.from('employees').update({ status: body.status }).eq('id', employeeId)
      if (error) throwDatabaseError(error)
      await writeAudit(
        client,
        employee.company_id,
        'Changed employee status',
        `employee:${employeeId}`,
        { status: employee.status },
        { status: body.status }
      )
      return { id: employeeId, status: body.status }
    }
    if (method === 'PUT') {
      const body = parseBody(options)
      await validateEmployeeAssignments(client, body)
      const { data: previous, error: lookupError } = await client
        .from('employees').select('*').eq('id', employeeId).maybeSingle()
      if (lookupError) throwDatabaseError(lookupError)
      if (!previous) throw new Error('Employee not found.')
      const { error } = await client.from('employees').update(body).eq('id', employeeId)
      if (error) throwDatabaseError(error)
      await writeAudit(client, body.company_id, 'Updated employee', `employee:${employeeId}`, previous, body)
      return { id: employeeId }
    }
    if (method === 'DELETE') return deleteEmployee(client, employeeId)
  }

  if ((resource === 'branches' || resource === 'departments') && segments.length === 1) {
    if (method === 'GET') {
      let query = client.from(resource).select('*')
      const companyId = url.searchParams.get('company_id')
      if (companyId) query = query.eq('company_id', Number(companyId))
      const { data, error } = await query
      if (error) throwDatabaseError(error)
      return data
    }
    if (method === 'POST') return createOrganizationUnit(client, resource, parseBody(options))
  }

  if (resource === 'attendance' && id === 'summary' && segments.length === 2 && method === 'GET') {
    return getAttendanceSummary(client, url)
  }

  if (resource === 'attendance' && id === 'policies' && action && method === 'GET') {
    const companyId = Number(action)
    if (!Number.isInteger(companyId) || companyId <= 0) throw new Error('Invalid company ID.')
    return getAttendancePolicy(client, companyId)
  }

  if (resource === 'attendance' && id === 'imports' && segments.length === 2 && method === 'GET') {
    return listAttendanceImports(client)
  }

  if (resource === 'attendance' && id === 'imports' && action && segments.length === 3 && method === 'GET') {
    return getAttendanceImport(client, action)
  }

  throw new Error(`Supabase API route is not implemented: ${method} ${url.pathname}`)
}
