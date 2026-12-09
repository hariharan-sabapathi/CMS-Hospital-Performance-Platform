{#-
    The reporting period of each ER measure, taken from the data.
    CMS reports measures over different periods (for example, EDV and OP_22
    cover an earlier year than OP_18), so each measure keeps its own dates.
-#}

with periods as (
    select distinct
        measure_id,
        start_date,
        end_date
    from {{ ref('stg_ed__throughput') }}
)

select
    {{ dbt_utils.generate_surrogate_key(['measure_id', 'start_date', 'end_date']) }} as period_key,
    measure_id,
    start_date,
    end_date
from periods
