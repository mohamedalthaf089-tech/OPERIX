export type UserRole = 'administrator' | 'manager' | 'staff';

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: UserRole;
  department: string;
  business_id: number;
  business_name: string;
  business_industry: string;
}

export interface Product {
  id: number;
  business_id: number;
  supplier_id: number | null;
  supplier_name?: string;
  name: string;
  sku: string;
  category: string;
  quantity: number;
  unit_price: number;
  reorder_threshold: number;
  unit: string;
  location: string;
  updated_at: string;
  created_at: string;
}

export interface InventoryTransaction {
  id: number;
  product_id: number;
  product_name: string;
  sku: string;
  transaction_type: 'stock_in' | 'stock_out' | 'adjustment';
  quantity_delta: number;
  previous_quantity: number;
  new_quantity: number;
  reason: string;
  actor_name: string;
  created_at: string;
}

export interface Customer {
  id: number;
  company_name: string;
  contact_name: string;
  email: string;
  phone: string;
  status: 'lead' | 'prospect' | 'active' | 'at_risk' | 'inactive';
  enquiry_topic: string;
  follow_up_date: string;
  estimated_value: number;
  assigned_name?: string;
  notes: string;
  is_overdue?: number;
  updated_at: string;
}

export interface CustomerInteraction {
  id: number;
  customer_id: number;
  interaction_type: string;
  summary: string;
  outcome: string;
  actor_name: string;
  created_at: string;
}

export interface Employee {
  id: number;
  employee_code: string;
  full_name: string;
  email: string;
  department: string;
  designation: string;
  status: 'active' | 'on_leave' | 'inactive';
  today_status: 'present' | 'absent' | 'late' | 'half_day' | null;
  check_in: string | null;
  check_out: string | null;
  attendance_notes: string | null;
  corrected_by: number | null;
}

export interface Supplier {
  id: number;
  name: string;
  contact_name: string;
  email: string;
  phone: string;
  country: string;
  lead_time_days: number;
  rating: number;
  status: 'active' | 'preferred' | 'under_review';
}

export interface Order {
  id: number;
  supplier_id: number | null;
  supplier_name?: string;
  order_number: string;
  title: string;
  items_summary: string;
  total_amount: number;
  status: 'placed' | 'processing' | 'dispatched' | 'in_transit' | 'delivered' | 'delayed';
  order_date: string;
  expected_delivery_date: string;
  actual_delivery_date: string | null;
  tracking_code: string;
  carrier: string;
  notes: string;
  updated_at: string;
}

export interface NotificationItem {
  id: number;
  title: string;
  description: string;
  priority: 'critical' | 'high' | 'medium' | 'low';
  category: 'inventory' | 'supply_chain' | 'crm' | 'attendance' | 'system';
  related_entity_type: string | null;
  related_entity_id: number | null;
  is_read: number;
  is_resolved: number;
  created_at: string;
}

export interface ActivityLog {
  id: number;
  actor_name: string;
  action: string;
  entity_type: string;
  details: string;
  is_simulated: number;
  created_at: string;
}

export interface DashboardSummary {
  last_updated: string;
  data_mode: string;
  // The optional ones are left out for staff.
  kpis: {
    total_products: number;
    inventory_value?: number;
    active_customers: number;
    total_employees?: number;
    present_today: number;
    pending_orders?: number;
    delayed_shipments?: number;
    active_alerts: number;
  };
  charts: {
    inventory_movement: Array<{ day: string; stock_in: number; stock_out: number }>;
    employee_attendance: Array<{ day: string; present: number; late: number; half_day: number; absent: number }>;
    customer_pipeline?: Array<{ status: string; count: number; value: number }>;
    order_status?: Array<{ status: string; count: number }>;
  };
  low_stock_alerts: Array<{
    id: number;
    name: string;
    sku: string;
    category: string;
    quantity: number;
    reorder_threshold: number;
    unit: string;
  }>;
  overdue_followups: Array<{
    id: number;
    company_name: string;
    contact_name: string;
    enquiry_topic: string;
    follow_up_date: string;
    status: string;
    estimated_value: number;
  }>;
  recent_activity: ActivityLog[];
  categories: string[];
}

export interface AIInsight {
  id: string;
  domain: string;
  priority: 'critical' | 'high' | 'medium' | 'low';
  title: string;
  observed_data: string;
  ai_recommendation: string;
  explanation: string;
}

export interface AIInsightsResponse {
  generated_at: string;
  data_source: string;
  methodology_note: string;
  insights: AIInsight[];
}
