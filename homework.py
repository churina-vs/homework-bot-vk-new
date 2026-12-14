import logging
import os
import random
import sys
import time

import requests
import vk_api
from dotenv import load_dotenv


load_dotenv()

PRACTICUM_TOKEN = os.getenv('PRACTICUM_TOKEN')
VK_TOKEN = os.getenv('VK_TOKEN')
VK_USER_ID = os.getenv('VK_USER_ID')

RETRY_PERIOD = 600
ENDPOINT = 'https://practicum.yandex.ru/api/user_api/homework_statuses/'
HEADERS = {'Authorization': f'OAuth {PRACTICUM_TOKEN}'}


HOMEWORK_VERDICTS = {
    'approved': 'Работа проверена: ревьюеру всё понравилось. Ура!',
    'reviewing': 'Работа взята на проверку ревьюером.',
    'rejected': 'Работа проверена: у ревьюера есть замечания.'
}

logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)
handler = logging.StreamHandler(sys.stdout)
handler.setLevel(logging.DEBUG)
formatter = logging.Formatter('%(asctime)s [%(levelname)s] %(message)s')
handler.setFormatter(formatter)
logger.addHandler(handler)


def check_tokens():
    """Проверяет наличие всех нужных токенов.

    Возвращает:
        bool: True, если все переменные окружения присутствуют и не пусты,
        иначе False.
    """
    required_vars = {
        'PRACTICUM_TOKEN': PRACTICUM_TOKEN,
        'VK_TOKEN': VK_TOKEN,
        'VK_USER_ID': VK_USER_ID,
    }
    for name, value in required_vars.items():
        if not value:
            logger.critical(
                f'Отсутствует обязательная переменная окружения: {name}'
            )
            return False
    return True


def get_api_answer(timestamp):
    """Делает запрос к эндпойнту.

    Возвращает ответ API в формате Python.
    При недоступности эндпойнта или неверном формате ответа
    бросает исключение.
    """
    try:
        homework_statuses = requests.get(
            ENDPOINT,
            headers=HEADERS,
            params={'from_date': timestamp}
        )

    except requests.exceptions.RequestException as error:
        raise ConnectionError(
            f'Сбой при запросе к эндпойнту {ENDPOINT}: {error}'
        )

    if homework_statuses.status_code != requests.codes.ok:
        raise ConnectionError(
            f'Эндпоинт {ENDPOINT} недоступен. '
            f'Код ответа API: {homework_statuses.status_code}'
        )

    try:
        return homework_statuses.json()

    except ValueError as error:
        raise ValueError(f'Неверный формат ответа API: {error}')


def check_response(response):
    """Проверяет ответ API на соответствие документации.

    Возвращает список домашних работ.
    Бросает TypeError, если структура ответа не соответствует ожиданиям,
    и KeyError, если в ответе нет обязательных ключей.
    """
    if not isinstance(response, dict):
        raise TypeError(
            f'Ответ API имеет неожиданную структуру: '
            f'{type(response)}, ожидается dict'
        )

    required_keys = ['homeworks', 'current_date']
    for key in required_keys:
        if key not in response:
            raise KeyError(f'Отсутствует обязательный ключ: {key}')

    if not isinstance(response['homeworks'], list):
        raise TypeError(
            f'Поле homeworks имеет неожиданный тип: '
            f'{type(response["homeworks"])}, ожидается list'
        )

    return response['homeworks']


def parse_status(homework):
    """Извлекает статус домашней работы и готовит сообщение.

    Возвращает сообщение для отправки в VK.
    Бросает KeyError, если в работе нет ключей homework_name или status,
    и ValueError, если статус не входит в HOMEWORK_VERDICTS.
    """
    try:
        homework_name = homework['homework_name']
        status_message = homework['status']

    except KeyError as error:
        raise KeyError(f'Отсутствует ожидаемый ключ в данных работы: {error}')

    if status_message not in HOMEWORK_VERDICTS:
        raise ValueError(
            f'Неожиданный статус домашней работы: {status_message}'
        )

    verdict = HOMEWORK_VERDICTS[status_message]
    return f'Изменился статус проверки работы "{homework_name}". {verdict}'


def send_message(vk, message):
    """Отправляет сообщение в VK.

    Возвращает True при успехе, False при сбое.
    Формирует логи:
        DEBUG: если сообщение отправлено успешно.
        ERROR: если произошла ошибка при отправке сообщения.
    """
    try:
        vk.messages.send(
            user_id=VK_USER_ID,
            message=message,
            random_id=random.randint(0, 100000)
        )
        logger.debug(f'Бот отправил сообщение "{message}"')
        return True
    except Exception as error:
        logger.error(f'Сбой при отправке сообщения в VK: {error}')
        return False


def main():
    """Основная логика работы бота."""
    logger.info('Бот запущен')

    if not check_tokens():
        logger.critical('Программа принудительно остановлена')
        sys.exit(1)

    # Создаем сессию для бота
    vk_session = vk_api.VkApi(token=VK_TOKEN)
    vk = vk_session.get_api()
    timestamp = int(time.time())

    last_error_message = None
    last_message = None

    while True:
        try:
            response = get_api_answer(timestamp)
            homeworks = check_response(response)
            timestamp = response.get('current_date', timestamp)

            if not homeworks:
                logger.debug('Отсутствие в ответе новых статусов')
            else:
                latest_homework = homeworks[0]
                message = parse_status(latest_homework)
                if message != last_message:
                    if send_message(vk, message):
                        last_message = message

        except Exception as error:
            error_message = f'Сбой в работе программы: {error}'
            logger.error(error_message)

            if error_message != last_error_message:
                last_error_message = error_message
                send_message(vk, error_message)

        else:
            last_error_message = None

        time.sleep(RETRY_PERIOD)


if __name__ == '__main__':
    main()
