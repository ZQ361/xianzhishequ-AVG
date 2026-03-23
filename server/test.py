# 写一个先知社区的爬虫
import requests
from bs4 import BeautifulSoup
import json
import time
import re
from urllib.parse import urljoin
import csv


class XianZhiSpider:
    def __init__(self):
        self.base_url = "https://xz.aliyun.com"
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9',
        })

    def get_page_count(self):
        """获取总页数"""
        try:
            response = self.session.get(self.base_url + '/')
            response.raise_for_status()
            soup = BeautifulSoup(response.text, 'html.parser')

            # 查找分页元素
            pagination = soup.find('ul', class_='pagination')
            if pagination:
                pages = pagination.find_all('li')
                # 获取倒数第二个页码（通常是最大页数）
                page_count = int(pages[-2].text.strip())
                return page_count
            return 1
        except Exception as e:
            print(f"获取页数失败: {e}")
            return 1

    def get_article_list(self, page=1):
        """获取文章列表"""
        url = f"{self.base_url}/news/{page}"
        articles = []

        try:
            response = self.session.get(url)
            response.raise_for_status()
            # 有格式的打印出来
            soup = BeautifulSoup(response.text, 'html.parser')

            # 查找文章列表
            article_items = soup.find_all('div', class_='topic-item')

            for item in article_items:
                article = {}

                # 提取标题和链接
                title_elem = item.find('h4', class_='topic-title')
                if title_elem and title_elem.find('a'):
                    article['title'] = title_elem.text.strip()
                    article['url'] = urljoin(self.base_url, title_elem.find('a')['href'])

                # 提取摘要
                summary_elem = item.find('div', class_='topic-summary')
                if summary_elem:
                    article['summary'] = summary_elem.text.strip()

                # 提取作者
                author_elem = item.find('span', class_='topic-author')
                if author_elem:
                    article['author'] = author_elem.text.strip()

                # 提取发布时间
                time_elem = item.find('span', class_='topic-time')
                if time_elem:
                    article['publish_time'] = time_elem.text.strip()

                # 提取标签
                tags = []
                tags_elem = item.find('div', class_='topic-tags')
                if tags_elem:
                    for tag in tags_elem.find_all('span'):
                        tags.append(tag.text.strip())
                    article['tags'] = tags

                # 提取阅读数和评论数
                meta_elem = item.find('div', class_='topic-meta')
                if meta_elem:
                    meta_text = meta_elem.text
                    read_match = re.search(r'阅读\s*(\d+)', meta_text)
                    comment_match = re.search(r'评论\s*(\d+)', meta_text)
                    if read_match:
                        article['read_count'] = int(read_match.group(1))
                    if comment_match:
                        article['comment_count'] = int(comment_match.group(1))

                if article:
                    articles.append(article)

            print(f"第 {page} 页获取到 {len(articles)} 篇文章")
            return articles

        except Exception as e:
            print(f"获取第 {page} 页失败: {e}")
            return []

    def get_article_detail(self, article_url):
        """获取文章详情"""
        try:
            response = self.session.get(article_url)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, 'html.parser')

            detail = {}

            # 提取文章内容
            content_elem = soup.find('div', class_='topic-content')
            if content_elem:
                detail['content'] = content_elem.get_text(strip=True, separator='\n')

            # 提取代码块
            code_blocks = []
            for pre in soup.find_all('pre'):
                code = pre.get_text(strip=True)
                if code:
                    code_blocks.append(code)
            detail['code_blocks'] = code_blocks

            # 提取图片链接
            images = []
            for img in soup.find_all('img'):
                src = img.get('src')
                if src:
                    images.append(urljoin(self.base_url, src))
            detail['images'] = images

            # 提取更新时间
            update_elem = soup.find('span', class_='topic-update-time')
            if update_elem:
                detail['update_time'] = update_elem.text.strip()

            return detail

        except Exception as e:
            print(f"获取文章详情失败 {article_url}: {e}")
            return {}

    def crawl(self, start_page=1, end_page=None, delay=1):
        """主爬取函数"""
        if end_page is None:
            end_page = self.get_page_count()

        all_articles = []

        for page in range(start_page, end_page + 1):
            print(f"正在爬取第 {page}/{end_page} 页...")

            articles = self.get_article_list(page)

            for i, article in enumerate(articles):
                print(f"  处理文章: {article.get('title', '未知标题')}")

                # 获取文章详情
                if 'url' in article:
                    detail = self.get_article_detail(article['url'])
                    article.update(detail)

                all_articles.append(article)

                # 避免请求过快
                if i < len(articles) - 1:
                    time.sleep(delay)

            # 页间延迟
            if page < end_page:
                time.sleep(delay * 2)

        return all_articles

    def save_to_json(self, data, filename='xianzhi_articles.json'):
        """保存为JSON文件"""
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print(f"数据已保存到 {filename}")

    def save_to_csv(self, data, filename='xianzhi_articles.csv'):
        """保存为CSV文件"""
        if not data:
            return

        # 提取所有可能的字段
        all_fields = set()
        for article in data:
            all_fields.update(article.keys())

        fieldnames = list(all_fields)

        with open(filename, 'w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(data)

        print(f"数据已保存到 {filename}")


# 使用示例
if __name__ == "__main__":
    spider = XianZhiSpider()

    # 爬取前2页
    articles = spider.crawl(start_page=1, end_page=2, delay=1)

    # 保存数据
    if articles:
        spider.save_to_json(articles)
        spider.save_to_csv(articles)
        print(f"总共爬取了 {len(articles)} 篇文章")