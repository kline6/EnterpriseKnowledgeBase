# -*- coding: utf-8 -*-
"""在 kline 中初始化 RAG 演示数据集：建知识库、上传文档、触发向量化。"""
import json
import os
import sys

import requests

BASE = 'http://127.0.0.1:18080'
WS = 'default'
EMBEDDING_ID = '42f63a3d-427e-11ef-b3ec-a8a1595801ab'
DOC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'rag_docs')


def login():
    r = requests.post(BASE + '/admin/api/user/login',
                      json={'username': 'kline', 'password': 'q123456789'}, timeout=30)
    data = r.json()
    if data.get('code') != 200:
        raise SystemExit('login failed: %s' % data)
    return data['data']['token']


def main():
    token = login()
    h = {'Authorization': 'Bearer ' + token}

    # 1. 知识库
    name = 'kline 企业制度与产品知识库'
    existing = requests.get(BASE + f'/admin/api/workspace/{WS}/knowledge', headers=h, timeout=30).json()
    kid = None
    for item in existing.get('data') or []:
        if item.get('name') == name:
            kid = item.get('id')
    if kid is None:
        r = requests.post(BASE + f'/admin/api/workspace/{WS}/knowledge/base', headers=h, timeout=120,
                          json={'name': name, 'desc': '产品定价、售后 SLA、报销制度等企业内规', 'folder_id': WS,
                                'embedding_model_id': EMBEDDING_ID})
        body = r.json()
        print('create knowledge:', body.get('code'), body.get('message'))
        if body.get('code') != 200:
            print(r.text[:500])
            return
        kid = body['data']['id']
    print('knowledge_id:', kid)

    # 2. 文档
    docs = sorted(os.listdir(DOC_DIR))
    for fn in docs:
        path = os.path.join(DOC_DIR, fn)
        with open(path, 'rb') as f:
            files = {'file': (fn, f, 'text/markdown')}
            data = {'name': fn}
            r = requests.post(BASE + f'/admin/api/workspace/{WS}/knowledge/{kid}/document',
                              headers=h, files=files, data=data, timeout=600)
        body = r.json()
        print('upload %-40s code=%s msg=%s' % (fn, body.get('code'), body.get('message')))
        if body.get('code') != 200:
            print(r.text[:300])

    # 3. 文档状态
    r = requests.get(BASE + f'/admin/api/workspace/{WS}/knowledge/{kid}/document/1/20', headers=h, timeout=60)
    body = r.json()
    for item in (body.get('data') or {}).get('records') or (body.get('data') or []):
        if isinstance(item, dict):
            print('doc: %-42s status=%s chars=%s' % (item.get('name'), item.get('status'), item.get('char_length')))


if __name__ == '__main__':
    main()


