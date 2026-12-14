export type StaffRoleId =
  | 'pharmacy_admin'
  | 'staff_pharmacist'
  | 'chief_pharmacist'
  | 'pharmacy_technician'
  | 'cashier'
  | 'pharmacy_student';

export interface StaffMember {
  id: string;
  username: string;
  email: string;
  full_name: string;
  phone_number?: string | null;
  professional_pin?: string | null;
  qualification?: string | null;
  roles: StaffRoleId[];
  is_active: boolean;
  must_change_password?: boolean;
  last_login_at?: string | null;
  created_at: string;
}

export interface StaffCreatePayload {
  username: string;
  email: string;
  full_name: string;
  password: string;
  phone_number?: string;
  professional_pin?: string;
  qualification?: string;
  role_ids: StaffRoleId[];
}

export interface StaffUpdatePayload {
  is_active?: boolean;
  role_ids?: StaffRoleId[];
}
