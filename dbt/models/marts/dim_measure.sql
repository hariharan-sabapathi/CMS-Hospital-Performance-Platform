select
    {{ dbt_utils.generate_surrogate_key(['measure_id']) }} as measure_key,
    measure_id,
    measure_name,
    short_name,
    patient_group,
    unit,
    lower_is_better
from {{ ref('measure_reference') }}
