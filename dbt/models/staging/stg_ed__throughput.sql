{#-
    Emergency Department measures: one row per hospital per measure.
    reported_value is the numeric score (minutes for OP_18a-d, percent for
    OP_22 and OP_23). It is NULL for EDV (a category) and when CMS reports
    "Not Available"; score_available says which.
-#}

with source as (
    select * from {{ source('raw', 'CMS_ED_MEASURES') }}
),

renamed as (
    select
        lpad(trim(facility_id), 6, '0')                     as ccn,
        trim(measure_id)                                    as measure_id,
        measure_name,
        cast(start_date as date)                            as start_date,
        cast(end_date as date)                              as end_date,
        case
            when lower(score_available) = 'true'
                then try_cast(score_numeric as double)
        end                                                 as reported_value,
        score_raw,
        lower(score_available) = 'true'                     as score_available,
        try_cast(sample_size as integer)                    as sample_size,
        footnote                                            as footnote_code
    from source
)

select * from renamed
