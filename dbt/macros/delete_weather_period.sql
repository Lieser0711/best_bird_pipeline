{% macro delete_weather_period() %}

    {% if is_incremental() %}

        DELETE FROM {{ this }}
        WHERE weather_date BETWEEN
            DATE '{{ var("weather_start_date") }}'
            AND DATE '{{ var("weather_end_date") }}'

    {% else %}

        SELECT 1

    {% endif %}

{% endmacro %}