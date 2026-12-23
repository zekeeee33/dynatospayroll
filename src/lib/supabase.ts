import { createClient } from '@supabase/supabase-js'

const supabaseUrl = import.meta.env.VITE_SUPABASE_URL?.trim()
const supabaseAnonKey = import.meta.env.VITE_SUPABASE_ANON_KEY?.trim()

export const supabase = supabaseUrl && supabaseAnonKey
  ? createClient(supabaseUrl, supabaseAnonKey, {
      auth: {
        autoRefreshToken: true,
        detectSessionInUrl: true,
        persistSession: true
      }
    })
  : null

export function requireSupabase() {
  if (!supabase) {
    throw new Error(
      'Supabase is not configured. Set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY in .env.local.'
    )
  }
  return supabase
}

const adminRoles = new Set([
  'Super Administrator',
  'Administrator',
  'Payroll Administrator'
])

export async function getAdminProfile(userId: string) {
  const { data, error } = await requireSupabase()
    .from('user_profiles')
    .select('id,name,email,role,company_id')
    .eq('id', userId)
    .maybeSingle()

  if (error) throw new Error(`Could not load your payroll profile: ${error.message}`)
  if (!data) {
    throw new Error('Your Supabase account has no payroll profile. Contact your administrator.')
  }
  if (!adminRoles.has(data.role)) {
    throw new Error('Administrator access is required.')
  }
  return data
}

export async function signInAsAdmin(email: string, password: string) {
  const client = requireSupabase()
  const { data, error } = await client.auth.signInWithPassword({ email, password })
  if (error) throw new Error(error.message)
  if (!data.user) throw new Error('Supabase did not return a signed-in user.')

  try {
    return await getAdminProfile(data.user.id)
  } catch (profileError) {
    const { error: signOutError } = await client.auth.signOut()
    if (signOutError) {
      const message = profileError instanceof Error
        ? profileError.message
        : 'Could not load your payroll profile.'
      throw new Error(`${message} Sign-out also failed: ${signOutError.message}`)
    }
    throw profileError
  }
}
