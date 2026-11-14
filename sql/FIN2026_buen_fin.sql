-- LANDING v1.107 / CONVERTE: promoción Buen Fin 2026
-- Código público: FIN2026
-- Vigencia silenciosa: hasta el 30 de noviembre de 2026 inclusive.
-- El cupón Stripe FIN2026 ya existe en modo real y aplica 25% una sola vez.

begin;

insert into coupons (
    coupon_code,
    discount_type,
    discount_value,
    duration_months,
    applies_to_plan,
    max_uses,
    valid_from,
    valid_until,
    is_active,
    coupon_kind,
    assignment_type,
    assigned_profile_id,
    assigned_email,
    first_charge_only,
    stripe_coupon_id,
    updated_at
)
values (
    'FIN2026',
    'percent',
    25,
    null,
    'all',
    null,
    date '2026-11-13',
    date '2026-11-30',
    true,
    'campaign',
    'bearer',
    null,
    null,
    true,
    'FIN2026',
    now()
)
on conflict (coupon_code) do update
set discount_type = excluded.discount_type,
    discount_value = excluded.discount_value,
    duration_months = excluded.duration_months,
    applies_to_plan = excluded.applies_to_plan,
    max_uses = excluded.max_uses,
    valid_from = excluded.valid_from,
    valid_until = excluded.valid_until,
    is_active = excluded.is_active,
    coupon_kind = excluded.coupon_kind,
    assignment_type = excluded.assignment_type,
    assigned_profile_id = excluded.assigned_profile_id,
    assigned_email = excluded.assigned_email,
    first_charge_only = excluded.first_charge_only,
    stripe_coupon_id = excluded.stripe_coupon_id,
    updated_at = now();

commit;

select
    coupon_code,
    discount_value,
    applies_to_plan,
    valid_from,
    valid_until,
    is_active,
    stripe_coupon_id
from coupons
where coupon_code = 'FIN2026';
