import re
import traceback

import pandas as pd
import requests
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

import config

DIGIT_REGEX = re.compile(r'\d+')


def build_url_with_params(url: str, params: dict | None = None) -> str:
    if params is None:
        return url

    request = requests.Request('GET', url, params=params).prepare()
    return request.url

def has_blocked(html: str) -> bool:
    html_lower = html.lower()

    return (
        'ip' in html_lower
        and 'vpn' in html_lower
        and 'доступ' in html_lower
        and 'проблема' in html_lower
        and 'продолжить' in html_lower
    )

def fetch_html_playwright(url: str, params: dict | None = None, wait_ms: int = 5000) -> tuple[str, str]:
    page_url = build_url_with_params(url, params)

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir='playwright_profile',
            headless=False,
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            )
        )

        page = context.new_page()
        page.goto(page_url, wait_until='domcontentloaded', timeout=60000)

        try:
            page.wait_for_load_state('networkidle', timeout=10000)
        except Exception:
            pass

        page.wait_for_timeout(wait_ms)

        html = page.content()

        if has_blocked(html):
            print('Обнаружена капча.')
            print('Реши капчу в открытом окне браузера.')
            input('Когда решишь капчу и страница загрузится, нажми Enter в консоли...')

            try:
                page.wait_for_load_state('networkidle', timeout=10000)
            except Exception:
                pass

            page.wait_for_timeout(2000)

        final_url = page.url
        html = page.content()

        context.close()

        return final_url, html


def collect_dataset():
    data = []

    for category in config.CATEGORIES:
        for room in config.ROOMS:
            url = category.format(room=room)

            try:
                print(f'Начинаем сбор с {url}')
                collected_data = collect_pages_in_one_category(
                    url,
                    config.IN_CATEGORY_COUNT
                )
                print(f'Собрано {len(collected_data)} квартир')
                data.extend(collected_data)
            except Exception as e:
                print(f'Произошла ошибка во время загрузки данных по ссылке: {url}')
                print(e)
                traceback.print_exc()

    df = pd.DataFrame(data)
    df.to_csv(config.DATASET_PATH, index=False)

    print(f'Датасет из {len(data)} квартир собран')
    print(f'Датасет сохранён по пути: {config.DATASET_PATH}')


def collect_pages_in_one_category(url: str, count: int) -> list[dict[str, str | int]]:
    data = []
    p = 1
    old_len = len(data)

    while len(data) < count:
        print(f'Загружаем страницу {p}')

        final_url, html = fetch_html_playwright(
            url,
            params={"p": p},
            wait_ms=5000
        )

        print(f'Фактический URL после редиректа: {final_url}')

        soup = BeautifulSoup(html, 'html.parser')
        items = soup.find_all('div', {'data-marker': 'item'})

        print(f'На странице найдено элементов: {len(items)}')

        for item in items:
            print(f'Начинаем собирать элемент со страницы {p}')

            try:
                current_item = {
                    'price': item.find('meta', {'itemprop': 'price'}).get('content')
                }

                location = item.find('div', {'data-marker': 'item-location'})
                location_paragraphs = location.find_all('p')

                if len(location_paragraphs) >= 1:
                    street_link = location_paragraphs[0].find(
                        'a',
                        {'data-marker': 'street_link'}
                    )
                    house_link = location_paragraphs[0].find(
                        'a',
                        {'data-marker': 'house_link'}
                    )

                    if street_link is not None:
                        current_item['street'] = street_link.text

                    if house_link is not None:
                        current_item['house'] = house_link.text


                if len(location_paragraphs) > 1:
                    current_item['district'] = location_paragraphs[1].find('span').text

                name = item.find('h5', {'itemprop': 'name'}).find(
                    'a',
                    {'itemprop': 'url'}
                ).text

                splitted_data = [x.strip() for x in name.split(',')]

                current_item['square'] = int(DIGIT_REGEX.findall(splitted_data[1])[0])
                current_item['floor'] = int(DIGIT_REGEX.findall(splitted_data[2])[0])
                current_item['url'] = final_url

                data.append(current_item)

                if len(data) >= count:
                    break

            except Exception as e:
                print(f'Не удалось обработать элемент: {item}')
                print(e)
                traceback.print_exc()

        if len(data) == old_len:
            break

        old_len = len(data)

        print(f'Собрана страница {p}')
        p = p + 1

    return data


if __name__ == '__main__':
    collect_dataset()