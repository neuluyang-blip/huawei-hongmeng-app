from flask import Blueprint, request, Response, jsonify
import requests
import re
from urllib.parse import urljoin, urlparse

proxy_bp = Blueprint('proxy', __name__)

# 目标网站配置
TARGET_DOMAIN = 'https://beian.miit.gov.cn'
ALLOWED_DOMAINS = ['beian.miit.gov.cn', 'www.beian.miit.gov.cn']

def modify_response_headers(response_headers):
    """修改响应头，移除阻止iframe的限制"""
    headers = {}
    for key, value in response_headers.items():
        # 移除阻止iframe的安全头
        if key.lower() in ['x-frame-options', 'content-security-policy', 'x-content-type-options']:
            continue
        headers[key] = value
    
    # 添加允许iframe的头
    headers['X-Frame-Options'] = 'ALLOWALL'
    headers['Access-Control-Allow-Origin'] = '*'
    headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS'
    headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization'
    
    return headers

def rewrite_content(content, base_url):
    """重写页面内容，修复相对路径和注入自定义样式"""
    if not content:
        return content
    
    try:
        # 修复相对路径
        content = re.sub(r'src="/', f'src="{base_url}/', content)
        content = re.sub(r'href="/', f'href="{base_url}/', content)
        content = re.sub(r'action="/', f'action="{base_url}/', content)
        
        # 修复相对路径（不以/开头的）
        content = re.sub(r'src="(?!http|//)', f'src="{base_url}/', content)
        content = re.sub(r'href="(?!http|//)', f'href="{base_url}/', content)
        
        # 注入自定义样式，使页面适合iframe显示
        custom_style = """
        <style>
        /* 华为风格注入 */
        body {
            margin: 0 !important;
            padding: 10px !important;
            font-family: 'Microsoft YaHei', 'PingFang SC', sans-serif !important;
        }
        
        /* 隐藏不必要的头部和导航 */
        .header, .nav, .navigation, .top-bar {
            display: none !important;
        }
        
        /* 调整主要内容区域 */
        .main-content, .content, .container {
            width: 100% !important;
            max-width: none !important;
            margin: 0 !important;
            padding: 10px !important;
        }
        
        /* 华为红色主题注入 */
        .btn-primary, .primary-btn, button[type="submit"] {
            background: linear-gradient(90deg, #E60012, #FF4444) !important;
            border-color: #E60012 !important;
            color: white !important;
        }
        
        /* 表单样式优化 */
        input, select, textarea {
            border: 2px solid #e1e8ed !important;
            border-radius: 8px !important;
            padding: 8px 12px !important;
        }
        
        input:focus, select:focus, textarea:focus {
            border-color: #E60012 !important;
            box-shadow: 0 0 0 3px rgba(230, 0, 18, 0.1) !important;
        }
        
        /* 缩放整个页面以适合iframe */
        html {
            zoom: 0.8;
            transform-origin: 0 0;
        }
        
        /* 移除滚动条 */
        ::-webkit-scrollbar {
            width: 6px;
        }
        
        ::-webkit-scrollbar-track {
            background: #f1f1f1;
        }
        
        ::-webkit-scrollbar-thumb {
            background: #E60012;
            border-radius: 3px;
        }
        </style>
        """
        
        # 在head标签中注入样式
        if '<head>' in content:
            content = content.replace('<head>', f'<head>{custom_style}')
        elif '<html>' in content:
            content = content.replace('<html>', f'<html><head>{custom_style}</head>')
        else:
            content = f'{custom_style}{content}'
        
        # 注入JavaScript来处理表单提交和页面交互
        custom_script = """
        <script>
        // 华为风格JavaScript注入
        document.addEventListener('DOMContentLoaded', function() {
            // 移除不必要的元素
            const elementsToHide = document.querySelectorAll('.header, .nav, .navigation, .top-bar, .footer');
            elementsToHide.forEach(el => el.style.display = 'none');
            
            // 优化表单样式
            const inputs = document.querySelectorAll('input, select, textarea');
            inputs.forEach(input => {
                input.style.borderRadius = '8px';
                input.style.border = '2px solid #e1e8ed';
                input.style.padding = '8px 12px';
            });
            
            // 优化按钮样式
            const buttons = document.querySelectorAll('button, .btn, input[type="submit"]');
            buttons.forEach(btn => {
                if (btn.type === 'submit' || btn.classList.contains('btn-primary')) {
                    btn.style.background = 'linear-gradient(90deg, #E60012, #FF4444)';
                    btn.style.borderColor = '#E60012';
                    btn.style.color = 'white';
                    btn.style.borderRadius = '8px';
                    btn.style.padding = '10px 20px';
                }
            });
            
            // 通知父页面iframe已加载完成
            if (window.parent !== window) {
                window.parent.postMessage({
                    type: 'iframe_loaded',
                    url: window.location.href
                }, '*');
            }
        });
        
        // 拦截表单提交，通知父页面
        document.addEventListener('submit', function(e) {
            if (window.parent !== window) {
                window.parent.postMessage({
                    type: 'form_submit',
                    form: e.target.action || window.location.href
                }, '*');
            }
        });
        </script>
        """
        
        # 在body结束标签前注入脚本
        if '</body>' in content:
            content = content.replace('</body>', f'{custom_script}</body>')
        else:
            content += custom_script
            
    except Exception as e:
        print(f"Content rewrite error: {e}")
    
    return content

@proxy_bp.route('/proxy')
@proxy_bp.route('/proxy/')
@proxy_bp.route('/proxy/<path:path>')
def proxy_request(path=''):
    """代理请求到目标网站"""
    try:
        # 构建目标URL
        if path:
            target_url = f"{TARGET_DOMAIN}/{path}"
        else:
            target_url = f"{TARGET_DOMAIN}/#/Integrated/index"
        
        # 获取查询参数
        query_string = request.query_string.decode('utf-8')
        if query_string:
            target_url += f"?{query_string}"
        
        print(f"Proxying request to: {target_url}")
        
        # 构建请求头
        headers = {}
        for key, value in request.headers.items():
            if key.lower() not in ['host', 'content-length']:
                headers[key] = value
        
        # 添加必要的请求头
        headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'Accept-Encoding': 'gzip, deflate, br',
            'Referer': TARGET_DOMAIN,
            'Origin': TARGET_DOMAIN
        })
        
        # 发送请求
        if request.method == 'GET':
            response = requests.get(target_url, headers=headers, timeout=30, allow_redirects=True)
        elif request.method == 'POST':
            response = requests.post(target_url, headers=headers, data=request.get_data(), timeout=30, allow_redirects=True)
        else:
            response = requests.request(request.method, target_url, headers=headers, data=request.get_data(), timeout=30)
        
        # 修改响应头
        response_headers = modify_response_headers(response.headers)
        
        # 处理内容类型
        content_type = response.headers.get('content-type', '').lower()
        
        if 'text/html' in content_type:
            # HTML内容需要重写
            content = response.text
            content = rewrite_content(content, TARGET_DOMAIN)
            
            return Response(
                content,
                status=response.status_code,
                headers=response_headers
            )
        else:
            # 其他类型内容直接返回
            return Response(
                response.content,
                status=response.status_code,
                headers=response_headers
            )
            
    except requests.exceptions.Timeout:
        return jsonify({'error': '请求超时，请稍后重试'}), 504
    except requests.exceptions.ConnectionError:
        return jsonify({'error': '无法连接到目标服务器'}), 502
    except Exception as e:
        print(f"Proxy error: {e}")
        return jsonify({'error': f'代理请求失败: {str(e)}'}), 500

@proxy_bp.route('/proxy/api/<path:path>', methods=['GET', 'POST', 'PUT', 'DELETE'])
def proxy_api_request(path):
    """代理API请求"""
    try:
        target_url = f"{TARGET_DOMAIN}/api/{path}"
        
        # 获取查询参数
        query_string = request.query_string.decode('utf-8')
        if query_string:
            target_url += f"?{query_string}"
        
        # 构建请求头
        headers = {}
        for key, value in request.headers.items():
            if key.lower() not in ['host', 'content-length']:
                headers[key] = value
        
        headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Referer': TARGET_DOMAIN,
            'Origin': TARGET_DOMAIN
        })
        
        # 发送请求
        response = requests.request(
            request.method,
            target_url,
            headers=headers,
            data=request.get_data(),
            timeout=30
        )
        
        # 修改响应头
        response_headers = modify_response_headers(response.headers)
        
        return Response(
            response.content,
            status=response.status_code,
            headers=response_headers
        )
        
    except Exception as e:
        print(f"API proxy error: {e}")
        return jsonify({'error': f'API代理请求失败: {str(e)}'}), 500

