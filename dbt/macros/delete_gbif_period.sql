{% macro delete_gbif_period() %}

    {% if is_incremental() %}

        DELETE FROM {{ this }}

        WHERE observation_date BETWEEN
            DATE '{{ var("gbif_start_date") }}'
            AND DATE '{{ var("gbif_end_date") }}'

    {% else %}

        SELECT 1

    {% endif %}

{% endmacro %}