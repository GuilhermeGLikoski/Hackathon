import os
from flask import Flask, render_template, request, redirect, url_for, flash
import firebase_admin
from firebase_admin import credentials
from firebase_admin import firestore
from datetime import datetime
import pytz

# --- CONFIGURAÇÃO DE AMBIENTE ---
# Fuso Horário de Brasília
TZ_BR = pytz.timezone('America/Sao_Paulo')

# --- CONFIGURAÇÃO DO FLASK E FIREBASE ---
app = Flask(__name__)
# Chave Secreta: essencial para o flash() funcionar. TROQUE ESTA CHAVE!
app.secret_key = 'sua_chave_secreta_forte_e_unica_aqui' 

# Nome do arquivo de chave de serviço do Firebase (DEVE ESTAR NA MESMA PASTA)
SERVICE_ACCOUNT_FILE = 'hackathon3c-firebase-adminsdk-fbsvc-c5547dcc74.json'
DB = None 

def inicializar_firebase():
    """Tenta inicializar a conexão com o Firebase."""
    global DB
    
    if DB:
        return True

    try:
        if not os.path.exists(SERVICE_ACCOUNT_FILE):
            print(f"❌ ERRO GRAVE: Chave de serviço não encontrada: {SERVICE_ACCOUNT_FILE}")
            return False
            
        if not firebase_admin._apps:
            cred = credentials.Certificate(SERVICE_ACCOUNT_FILE)
            firebase_admin.initialize_app(cred)
            
        DB = firestore.client()
        print("✅ Firebase inicializado e conectado ao Firestore!")
        return True
        
    except Exception as e:
        print(f"❌ Erro ao inicializar o Firebase: {e}")
        return False

inicializar_firebase()


# --- FUNÇÕES DE AJUDA ---

def get_reservas():
    """Busca todas as reservas no Firestore."""
    if not DB:
        return []
    
    reservas = []
    try:
        # Busca todas as reservas, ordenadas pela data da reserva e horário
        reservas_ref = DB.collection('reservas').order_by('data_reserva').order_by('horario').stream()
        for doc in reservas_ref:
            reserva = doc.to_dict()
            # Trata o Firestore Timestamp para exibição no fuso horário BR
            if 'data_criacao' in reserva and hasattr(reserva['data_criacao'], 'astimezone'):
                 reserva['data_criacao_formatada'] = reserva['data_criacao'].astimezone(TZ_BR).strftime('%d/%m/%Y às %H:%M')
            else:
                 reserva['data_criacao_formatada'] = 'N/A'
                 
            reservas.append({'id': doc.id, **reserva})
    except Exception as e:
        print(f"Erro ao buscar reservas: {e}")
        flash(f"Erro ao buscar reservas: {e}", 'error')
        
    return reservas


# --- ROTAS DA APLICAÇÃO ---

@app.route('/')
def index():
    """Rota para a página inicial e dashboard."""
    
    reservas_hoje = 0
    equipamentos_offline = 0 
    
    if DB:
        try:
            hoje = datetime.now(TZ_BR).strftime('%Y-%m-%d')
            # Filtro para contar apenas as reservas do dia atual
            reservas_ref = DB.collection('reservas').where('data_reserva', '==', hoje).stream()
            reservas_hoje = len(list(reservas_ref))
            
            # (Simulando a busca de equipamentos offline)
            # equipamentos_ref = DB.collection('equipamentos').where('status', '==', 'offline').stream()
            # equipamentos_offline = len(list(equipamentos_ref))
            
        except Exception as e:
            print(f"Erro ao buscar dados do Dashboard: {e}")

    return render_template('index.html', 
                           reservas_hoje=reservas_hoje,
                           equipamentos_offline=equipamentos_offline)


@app.route('/enviar_feedback', methods=['POST'])
def enviar_feedback():
    """Processa o formulário de feedback (Rota: /enviar_feedback)."""
    if not DB:
        flash('Erro de conexão com o banco de dados. Tente mais tarde.', 'error')
        return redirect(url_for('index'))

    nome = request.form.get('nome')
    mensagem = request.form.get('mensagem')
    
    if not nome or not mensagem:
        flash('Nome e mensagem são obrigatórios para o feedback.', 'error')
        return redirect(url_for('index'))
        
    feedback_data = {
        'nome': nome,
        'mensagem': mensagem,
        'data_registro': firestore.SERVER_TIMESTAMP,
    }

    try:
        DB.collection('feedbacks').add(feedback_data)
        flash('📝 Feedback enviado com sucesso!', 'success')
    except Exception as e:
        flash('❌ Erro ao enviar feedback. Tente novamente.', 'error')
        
    return redirect(url_for('index'))


@app.route('/novas-reservas', methods=['GET', 'POST'])
def novas_reservas():
    """Rota para o formulário de reserva (Rota: /novas-reservas)."""
    
    if request.method == 'POST':
        if not DB:
            flash('Erro de conexão com o banco de dados. Tente mais tarde.', 'error')
            return redirect(url_for('novas_reservas'))
            
        laboratorio = request.form.get('laboratorio')
        horario = request.form.get('horario')
        turma = request.form.get('turma')
        professor = request.form.get('professor', 'Professor Desconhecido') 
        data_reserva = request.form.get('data_reserva', datetime.now(TZ_BR).strftime('%Y-%m-%d'))

        if not all([laboratorio, horario, turma, professor]):
              flash('Todos os campos são obrigatórios.', 'error')
              return redirect(url_for('novas_reservas'))

        reserva_data = {
            'laboratorio': laboratorio,
            'horario': horario,
            'turma': turma,
            'data_reserva': data_reserva,
            'status': 'Pendente', 
            'data_criacao': firestore.SERVER_TIMESTAMP,
            'professor': professor
        }
        
        try:
            DB.collection('reservas').add(reserva_data)
            flash(f'✅ Reserva de {laboratorio} solicitada para {data_reserva} às {horario}!', 'success')
            return redirect(url_for('horarios')) 
        except Exception as e:
            flash(f'❌ Erro ao salvar a reserva: {e}. Tente novamente.', 'error')
            return redirect(url_for('novas_reservas'))

    return render_template('novas-reservas.html')


@app.route('/horarios')
def horarios():
    """Rota para a visualização de horários (Rota: /horarios)."""
    reservas = get_reservas()
    return render_template('horarios.html', reservas=reservas)


@app.route('/reservas/confirmar/<reserva_id>', methods=['POST'])
def confirmar_reserva(reserva_id):
    """
    Rota para a área administrativa (Informática) confirmar uma reserva.
    Usa POST para segurança, impedindo confirmação acidental via GET.
    """
    if not DB:
        flash('Erro de conexão com o banco de dados. Operação cancelada.', 'error')
        return redirect(url_for('horarios'))

    try:
        # 1. Cria a referência do documento
        reserva_ref = DB.collection('reservas').document(reserva_id)

        # 2. Atualiza o status para 'Confirmado' e adiciona um timestamp de confirmação
        reserva_ref.update({
            'status': 'Confirmado',
            'data_confirmacao': firestore.SERVER_TIMESTAMP,
        })

        flash(f'✅ Reserva confirmada com sucesso! ID: {reserva_id}.', 'success')
        
    except Exception as e:
        print(f"Erro ao confirmar reserva {reserva_id}: {e}")
        flash('❌ Erro ao confirmar a reserva. Verifique o ID e tente novamente.', 'error')

    return redirect(url_for('horarios'))


@app.route('/area-professor')
def area_professor():
    """Rota para a área do professor (Rota: /area-professor)."""
    return render_template('area-professor.html')

@app.route('/confirmacao')
def confirmacao():
    """Rota para a página de check-in/confirmação (Rota: /confirmacao)."""
    return render_template('confirmacao-presenca.html')


# --- INÍCIO DO SERVIDOR ---
if __name__ == '__main__':
    app.run(debug=True)
