{#
  By default dbt names custom schemas "<target schema>_<custom schema>",
  e.g. ANALYTICS_STAGING. This override uses the custom name as-is, so the
  layers are simply STAGING, INTERMEDIATE, MARTS and SEEDS in Snowflake.
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim | upper }}
    {%- endif -%}
{%- endmacro %}
