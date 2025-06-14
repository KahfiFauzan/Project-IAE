// Fungsi untuk menampilkan pesan flash
function flash(message, type) {
    const errorMessageDiv = document.getElementById('preBookingErrorMessage');
    if (!errorMessageDiv) {
        console.error('Element preBookingErrorMessage tidak ditemukan');
        return;
    }

    errorMessageDiv.textContent = message;
    errorMessageDiv.classList.remove('show');
    errorMessageDiv.classList.add('alert', `alert-${type}`);
    errorMessageDiv.classList.add('show');
    setTimeout(() => {
        errorMessageDiv.classList.remove('show');
    }, 5000);
}

// Inisialisasi variabel global
(function() {
    'use strict';
    let maxSeatsForSelectedTicket = 0;
    let selectedTicketIdValue = null;

    // Event listener untuk form
    document.addEventListener('DOMContentLoaded', function() {
        const form = document.getElementById('preBookingForm');
        if (form) {
            form.addEventListener('submit', function(event) {
                event.preventDefault();
                
                const customerName = document.getElementById('customer_name_input').value.trim();
                const selectedTicket = document.querySelector('input[name="selected_ticket"]:checked');
                const seatCount = document.getElementById('seat_count_input').value;

                if (!customerName) {
                    flash('Nama pelanggan tidak boleh kosong', 'danger');
                    return;
                }

                if (!selectedTicket) {
                    flash('Silakan pilih tiket terlebih dahulu', 'danger');
                    return;
                }

                if (!seatCount || seatCount <= 0) {
                    flash('Jumlah kursi harus lebih dari 0', 'danger');
                    return;
                }

                const ticketId = selectedTicket.value;
                const ticket = window.ticketsData.find(t => t.id === ticketId);
                if (!ticket) {
                    flash('Tiket tidak valid', 'danger');
                    return;
                }

                if (seatCount > ticket.available_seats) {
                    flash(`Jumlah kursi yang dipilih melebihi jumlah kursi tersedia (${ticket.available_seats})`, 'danger');
                    return;
                }

                form.action = `/select_seats?ticket_id=${ticketId}&customer_name=${encodeURIComponent(customerName)}&seat_count=${seatCount}`;
                form.submit();
            });
        }
    });
})();
